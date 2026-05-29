import math
import os

import stripe
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from utils.jwt_auth import get_current_user
from utils.error_logging import log_error
from app.schemas import (
    CheckoutSessionResponse,
    ConnectOnboardingResponse,
    ConnectRefreshResponse,
    ConnectStatusResponse,
    StripeCapabilities,
)

router = APIRouter(tags=["stripe"])

# Stripe configuration
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY")
STRIPE_PAYMENT_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET")
STRIPE_CONNECT_WEBHOOK_SECRET = os.environ.get("STRIPE_CONNECT_WEBHOOK_SECRET")
PLATFORM_FEE_PERCENT = float(os.environ.get("PLATFORM_FEE_PERCENT", "0.15"))

_railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
BASE_URL = f"https://{_railway_domain}" if _railway_domain else "http://localhost:5001"
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")

# Minimum cents we always leave with the creator. Stripe rejects an
# application_fee that meets or exceeds the charge, so for tiny prices the
# percentage-based fee gets clamped down. With a $0.50 floor a creator earns
# at least 50¢ on any successful charge.
MIN_CREATOR_PAYOUT_CENTS = 50


def _application_fee_cents(price: int) -> int:
    """Platform fee in cents, clamped so it never approaches the charge amount.

    `math.ceil` of a tiny price * 15% can equal or exceed the price itself
    (e.g. a $0.01 test charge yields a $1.00 fee), which Stripe rejects.
    Clamp at `price - MIN_CREATOR_PAYOUT_CENTS` and never go negative.
    """
    raw = math.ceil(price * PLATFORM_FEE_PERCENT)
    ceiling = max(0, price - MIN_CREATOR_PAYOUT_CENTS)
    return max(0, min(raw, ceiling))


# ---------------------------------------------------------------------------
# Checkout
# ---------------------------------------------------------------------------


@router.post("/checkout/create-session", response_model=CheckoutSessionResponse)
def create_checkout_session(
    creator_id: str,
    series_id: int,
    content_id: int,
    content_type: str,
    title: str,
    price: int,
    currency: str,
    user_id: str = Depends(get_current_user),
    success_url: str | None = None,
    cancel_url: str | None = None,
):
    """Create a Stripe Checkout Session for purchasing content. Customer derived from JWT."""
    try:
        stripe_account = db.user_stripe_accounts.get_by_user(creator_id)
        if not stripe_account:
            return JSONResponse({"error": "Creator has not connected Stripe"}, status_code=400)

        application_fee = _application_fee_cents(price)

        checkout_session = stripe.checkout.Session.create(
            line_items=[
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {"name": title},
                        "unit_amount": price,
                    },
                    "quantity": 1,
                }
            ],
            mode="payment",
            success_url=success_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=success",
            cancel_url=cancel_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=cancel",
            payment_intent_data={
                "application_fee_amount": application_fee,
                "metadata": {
                    "customer_id": str(user_id),
                    "creator_id": str(creator_id),
                    "series_id": str(series_id),
                    "content_id": str(content_id),
                    "content_type": content_type,
                },
            },
            stripe_account=stripe_account.stripe_account_id,
        )

        return CheckoutSessionResponse(
            checkout_url=checkout_session.url,
            session_id=checkout_session.id,
        )

    except stripe.StripeError as e:
        log_error("stripe_error", str(e), endpoint="/checkout/create-session", user_id=user_id, exc=e)
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        log_error("checkout_error", str(e), endpoint="/checkout/create-session", user_id=user_id, exc=e)
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/checkout/create-guest-session", response_model=CheckoutSessionResponse)
def create_guest_checkout_session(
    creator_id: str,
    series_id: int,
    content_id: int,
    content_type: str,
    title: str,
    price: int,
    currency: str,
    guest_id: str,
    success_url: str | None = None,
    cancel_url: str | None = None,
):
    """Create a Stripe Checkout Session for a guest buyer. No auth required.

    guest_id must be a frontend-generated UUID prefixed with 'guest_'.
    Stripe collects the buyer's email; the webhook resolves it to a Supabase user.
    """
    try:
        stripe_account = db.user_stripe_accounts.get_by_user(creator_id)
        if not stripe_account:
            return JSONResponse({"error": "Creator has not connected Stripe"}, status_code=400)

        application_fee = _application_fee_cents(price)

        checkout_session = stripe.checkout.Session.create(
            line_items=[
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {"name": title},
                        "unit_amount": price,
                    },
                    "quantity": 1,
                }
            ],
            mode="payment",
            customer_creation="always",
            success_url=success_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=success",
            cancel_url=cancel_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=cancel",
            payment_intent_data={
                "application_fee_amount": application_fee,
                "metadata": {
                    "customer_id": guest_id,
                    "creator_id": str(creator_id),
                    "series_id": str(series_id),
                    "content_id": str(content_id),
                    "content_type": content_type,
                },
            },
            stripe_account=stripe_account.stripe_account_id,
        )

        return CheckoutSessionResponse(
            checkout_url=checkout_session.url,
            session_id=checkout_session.id,
        )

    except stripe.StripeError as e:
        log_error("stripe_error", str(e), endpoint="/checkout/create-guest-session", exc=e)
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        log_error("checkout_error", str(e), endpoint="/checkout/create-guest-session", exc=e)
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# Payment Webhooks
# ---------------------------------------------------------------------------


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    """Handle Stripe webhook events for payment completion."""
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")

    if not sig_header:
        return JSONResponse({"error": "Missing signature"}, status_code=400)

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, STRIPE_PAYMENT_WEBHOOK_SECRET)
    except ValueError:
        return JSONResponse({"error": "Invalid payload"}, status_code=400)
    except stripe.SignatureVerificationError:
        return JSONResponse({"error": "Invalid signature"}, status_code=400)

    try:
        if event["type"] == "payment_intent.succeeded":
            payment_intent = event["data"]["object"]
            _handle_successful_payment(payment_intent)
        elif event["type"] == "payment_intent.payment_failed":
            payment_intent = event["data"]["object"]
            print(f"Payment failed for payment_intent: {payment_intent['id']}")

        return JSONResponse({"status": "success"})

    except Exception as e:
        log_error("stripe_webhook_error", str(e), endpoint="/stripe/webhook", exc=e)
        return JSONResponse({"error": str(e)}, status_code=500)


def _stripe_get(obj, key, default=None):
    """Safely read a field from a Stripe SDK object or a plain dict."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    # Stripe SDK v5+ StripeObject: use [] which calls __getitem__
    try:
        return obj[key]
    except (KeyError, IndexError):
        return default


def _resolve_guest_to_user_id(payment_intent, creator_id: str) -> str | None:
    """Resolve a guest checkout to a real Supabase user ID.

    Fetches the buyer's email from the Stripe checkout session, then finds or
    creates a Supabase user and sends them an invite email.
    """
    payment_intent_id = _stripe_get(payment_intent, "id")

    # Get the buyer's email from the checkout session
    try:
        stripe_account_record = db.user_stripe_accounts.get_by_user(creator_id)
        stripe_account_id = stripe_account_record.stripe_account_id if stripe_account_record else None

        list_kwargs = {"payment_intent": payment_intent_id, "limit": 1}
        if stripe_account_id:
            list_kwargs["stripe_account"] = stripe_account_id

        sessions = stripe.checkout.Session.list(**list_kwargs)
        if not sessions.data:
            print(f"No checkout session found for payment_intent {payment_intent_id}")
            return None

        customer_details = _stripe_get(sessions.data[0], "customer_details")
        email = _stripe_get(customer_details, "email") if customer_details else None
        if not email:
            print(f"No email in checkout session for payment_intent {payment_intent_id}")
            return None
    except stripe.StripeError as e:
        print(f"Stripe error resolving guest for payment_intent {payment_intent_id}: {e}")
        return None

    # Security: never grant access to a pre-existing account just because the
    # email matches — a typo at checkout would gift content to a stranger. The
    # only way access is granted is via the invite/magic-link email: the buyer
    # has to prove they control the inbox by clicking through.
    #
    # If Supabase returns an existing user.id from invite_user_by_email (its
    # standard behaviour when the email is already registered), that's still OK
    # because the user has to click the magic link before access is usable in
    # any practical sense — and the access row is keyed to the verified user.
    try:
        response = db.client.auth.admin.invite_user_by_email(
            email,
            options={"redirect_to": f"{FRONTEND_URL}/accept-invite"},
        )
        if response and response.user:
            return str(response.user.id)
        print(f"invite_user_by_email returned no user for {email}")
        return None
    except Exception as e:
        # Do NOT fall back to a get-user-by-email lookup here. That path would
        # silently grant access to whatever account happens to own this email,
        # which is exactly the typo-fraud vector we're closing.
        print(
            f"Error inviting guest user {email} (aborting access grant to "
            f"avoid typo fraud): {e}"
        )
        return None


def _handle_successful_payment(payment_intent):
    """Process a successful payment from a payment intent."""
    metadata = _stripe_get(payment_intent, "metadata", {})
    customer_id = _stripe_get(metadata, "customer_id")
    creator_id = _stripe_get(metadata, "creator_id")
    series_id = _stripe_get(metadata, "series_id")
    content_id = _stripe_get(metadata, "content_id")
    content_type = _stripe_get(metadata, "content_type") or "episode"

    if customer_id and customer_id.startswith("guest_"):
        resolved_id = _resolve_guest_to_user_id(payment_intent, creator_id)
        if not resolved_id:
            print(f"Could not resolve guest {customer_id} to a Supabase user — aborting payment record")
            return
        customer_id = resolved_id

    stripe_transaction_id = _stripe_get(payment_intent, "id")
    amount = _stripe_get(payment_intent, "amount") or 0
    currency = _stripe_get(payment_intent, "currency") or "usd"

    # Idempotency without dropping access: both the transaction record AND the
    # access grant must already exist before we early-return. If a previous run
    # crashed between them, a Stripe retry should backfill the missing half.
    existing_transaction = db.transactions.get_by_stripe_id(stripe_transaction_id)
    if existing_transaction:
        if content_type == "event":
            registration = db.event_registrations.get_by_event_and_user(
                int(content_id), customer_id
            )
            if registration and getattr(registration, "status", "active") == "active":
                return
        else:
            if db.user_access.has_access(customer_id, content_id, content_type):
                return
        print(
            f"Re-granting access for transaction {stripe_transaction_id}: previous run did not complete"
        )

    # Grant access FIRST. Both grant_access and create_registration are now
    # idempotent (no-op if the row already exists), so retries are safe.
    if content_type == "event":
        db.event_registrations.create_registration(
            event_id=int(content_id),
            user_id=customer_id,
            price_paid=amount,
            currency=currency,
        )
    else:
        db.user_access.grant_access(
            user_id=customer_id,
            series_id=series_id,
            content_id=content_id,
            content_type=content_type,
        )

    # Record the transaction last. If a prior attempt crashed before this point,
    # a Stripe retry re-runs both halves and the idempotency check above lets
    # the access grant skip cleanly.
    if not existing_transaction:
        transaction = db.transactions.create(
            stripe_transaction_id=stripe_transaction_id,
            customer_id=customer_id,
            creator_id=creator_id,
            series_id=series_id,
            content_id=content_id,
            content_type=content_type,
            price=amount,
            currency=currency,
        )
        # Backfill transaction_id on the event registration once we have it
        if content_type == "event":
            registration = db.event_registrations.get_by_event_and_user(
                int(content_id), customer_id
            )
            if registration and getattr(registration, "transaction_id", None) is None:
                db.event_registrations.update(
                    registration.id, transaction_id=transaction.id
                )

    print(f"Payment successful: user {customer_id} — {content_type} {content_id}")


# ---------------------------------------------------------------------------
# Stripe Connect
# ---------------------------------------------------------------------------


@router.post("/stripe/connect", response_model=ConnectOnboardingResponse)
def create_connected_account(
    user_id: str = Depends(get_current_user),
    return_url: str | None = None,
    refresh_url: str | None = None,
):
    """Create a Stripe Express connected account and return the onboarding URL."""
    try:
        _refresh = refresh_url or BASE_URL + f"/stripe/connect/refresh-redirect?user_id={user_id}"
        _return = return_url or BASE_URL + f"/stripe/connect/return?user_id={user_id}"

        existing = db.user_stripe_accounts.get_by_user(user_id)
        if existing:
            account_link = stripe.AccountLink.create(
                account=existing.stripe_account_id,
                refresh_url=_refresh,
                return_url=_return,
                type="account_onboarding",
            )
            return ConnectOnboardingResponse(
                onboarding_url=account_link.url,
                stripe_account_id=existing.stripe_account_id,
            )

        account = stripe.Account.create(
            type="express",
            metadata={"user_id": str(user_id)},
            capabilities={
                "card_payments": {"requested": True},
                "transfers": {"requested": True},
            },
        )

        db.user_stripe_accounts.create(
            user_id=user_id,
            stripe_account_id=account.id,
        )

        account_link = stripe.AccountLink.create(
            account=account.id,
            refresh_url=_refresh,
            return_url=_return,
            type="account_onboarding",
        )

        return ConnectOnboardingResponse(
            onboarding_url=account_link.url,
            stripe_account_id=account.id,
        )

    except stripe.StripeError as e:
        log_error("stripe_error", str(e), endpoint="/stripe/connect", user_id=user_id, exc=e)
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        log_error("stripe_connect_error", str(e), endpoint="/stripe/connect", user_id=user_id, exc=e)
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/stripe/connect/refresh", response_model=ConnectRefreshResponse)
def refresh_onboarding_link(
    user_id: str = Depends(get_current_user),
    return_url: str | None = None,
    refresh_url: str | None = None,
):
    """Generate a new onboarding link for an existing connected account."""
    try:
        existing = db.user_stripe_accounts.get_by_user(user_id)
        if not existing:
            return JSONResponse({"error": "No connected account found"}, status_code=404)

        account_link = stripe.AccountLink.create(
            account=existing.stripe_account_id,
            refresh_url=refresh_url or BASE_URL + f"/stripe/connect/refresh-redirect?user_id={user_id}",
            return_url=return_url or BASE_URL + f"/stripe/connect/return?user_id={user_id}",
            type="account_onboarding",
        )

        return ConnectRefreshResponse(onboarding_url=account_link.url)

    except stripe.StripeError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@router.get("/stripe/connect/status", response_model=ConnectStatusResponse)
def get_connect_status(user_id: str = Depends(get_current_user)):
    """Check a creator's Stripe connected account status with live capability details."""
    existing = db.user_stripe_accounts.get_by_user(user_id)
    if not existing:
        return ConnectStatusResponse(
            connected=False,
            onboarding_complete=False,
            charges_enabled=False,
            capabilities=StripeCapabilities(),
            pending_requirements=[],
            errors=[],
        )

    try:
        account = stripe.Account.retrieve(existing.stripe_account_id)
    except stripe.StripeError as e:
        # Stripe API call failed — return cached DB values so the frontend
        # doesn't see a 500 (which also strips CORS headers via the unhandled-exception path).
        log_error("stripe_error", str(e), endpoint="/stripe/connect/status", user_id=user_id, exc=e)
        return ConnectStatusResponse(
            connected=True,
            stripe_account_id=existing.stripe_account_id,
            onboarding_complete=getattr(existing, "onboarding_complete", False),
            charges_enabled=getattr(existing, "charges_enabled", False),
            capabilities=StripeCapabilities(),
            pending_requirements=[],
            errors=[str(e)],
        )
    except Exception as e:
        log_error("stripe_connect_error", str(e), endpoint="/stripe/connect/status", user_id=user_id, exc=e)
        return JSONResponse({"error": "Failed to retrieve Stripe account status"}, status_code=500)

    charges_enabled = _stripe_get(account, "charges_enabled") or False
    # `onboarding_complete` is what the UI uses to say "you can receive payments."
    # Stripe's `details_submitted` only means the form was filled — verification
    # (identity, banking) may still be in flight, which is when `charges_enabled`
    # is false. Use `charges_enabled` as the source of truth.
    onboarding_complete = charges_enabled

    db.user_stripe_accounts.update_status(
        stripe_account_id=existing.stripe_account_id,
        onboarding_complete=onboarding_complete,
        charges_enabled=charges_enabled,
    )

    capabilities = _stripe_get(account, "capabilities")
    requirements = _stripe_get(account, "requirements")

    return ConnectStatusResponse(
        connected=True,
        stripe_account_id=existing.stripe_account_id,
        onboarding_complete=onboarding_complete,
        charges_enabled=charges_enabled,
        capabilities=StripeCapabilities(
            card_payments=_stripe_get(capabilities, "card_payments") or "inactive",
            transfers=_stripe_get(capabilities, "transfers") or "inactive",
        ),
        pending_requirements=list(_stripe_get(requirements, "currently_due") or []),
        errors=list(_stripe_get(requirements, "errors") or []),
    )


@router.post("/stripe/connect/webhook")
async def stripe_connect_webhook(request: Request):
    """Handle Stripe webhook events for connected account updates."""
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")

    if not sig_header:
        return JSONResponse({"error": "Missing signature"}, status_code=400)

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, STRIPE_CONNECT_WEBHOOK_SECRET)
    except ValueError:
        return JSONResponse({"error": "Invalid payload"}, status_code=400)
    except stripe.SignatureVerificationError:
        return JSONResponse({"error": "Invalid signature"}, status_code=400)

    if event["type"] == "account.updated":
        account = event["data"]["object"]
        stripe_account_id = account["id"]
        charges_enabled = _stripe_get(account, "charges_enabled") or False
        details_submitted = _stripe_get(account, "details_submitted") or False

        # See /stripe/connect/status: use charges_enabled (not details_submitted)
        # as the source of truth for onboarding_complete.
        db.user_stripe_accounts.update_status(
            stripe_account_id=stripe_account_id,
            onboarding_complete=charges_enabled,
            charges_enabled=charges_enabled,
        )

        print(
            f"Connect account updated: {stripe_account_id} charges_enabled={charges_enabled} details_submitted={details_submitted}"
        )

    return JSONResponse({"status": "ok"})
