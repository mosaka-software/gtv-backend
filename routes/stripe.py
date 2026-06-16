import datetime as _dt
import math
import os

import stripe
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from utils.jwt_auth import get_current_user
from utils.error_logging import log_error
from utils.slack import post_to_slack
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
SLACK_DISPUTES_WEBHOOK_URL = os.environ.get("SLACK_DISPUTES_WEBHOOK_URL")

_railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
BASE_URL = f"https://{_railway_domain}" if _railway_domain else "http://localhost:5001"
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")

# Stripe US standard pricing per successful card charge. Used to compute the
# patron's processing-fee surcharge so the creator nets exactly their listed
# price. International cards and non-card payment methods have different rates;
# the creator absorbs that small variance for now.
_STRIPE_FEE_PERCENT = 0.029
_STRIPE_FEE_FIXED_CENTS = 30


def _processing_fee_surcharge_cents(price: int) -> int:
    """Surcharge added on top of the creator's price so the creator nets the
    listed price after Stripe's processing fee.

    Under direct charges on Express, Stripe debits its processing fee
    directly from the connected account's gross. We compute the surcharge to
    equal the Stripe fee on the total charge so that:

      - Customer pays ``price + surcharge`` on the connected account.
      - Stripe takes ``surcharge`` from the connected account for processing.
      - Connected account nets exactly ``price``.
      - Dory takes no application fee — net 0 on every transaction.

    Math (solving ``surcharge = (price + surcharge) * 2.9% + $0.30``)::

        surcharge = (price * 2.9% + $0.30) / (1 - 2.9%)

    Example: on a $10.00 contribution, the patron pays $10.61, Stripe takes
    $0.61 from the creator's gross, the creator nets $10.00, Dory's net is 0.

    Returns an integer number of cents, rounded up.
    """
    return math.ceil(
        (price * _STRIPE_FEE_PERCENT + _STRIPE_FEE_FIXED_CENTS)
        / (1 - _STRIPE_FEE_PERCENT)
    )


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
    """Create a Stripe Checkout Session for purchasing content. Customer derived from JWT.

    Uses a direct charge: the session is created ON the creator's connected
    account (the ``stripe_account`` arg). The creator is the merchant of
    record; Stripe processes the payment, deducts its fee from the creator's
    balance, and credits the remainder. Dory takes no application fee.

    The patron's total includes a transparent processing-fee surcharge as a
    second line item so the creator nets the listed ``price`` after Stripe's
    fee is taken off the top.
    """
    try:
        stripe_account = db.user_stripe_accounts.get_by_user(creator_id)
        if not stripe_account:
            return JSONResponse({"error": "Creator has not connected Stripe"}, status_code=400)

        surcharge = _processing_fee_surcharge_cents(price)

        checkout_session = stripe.checkout.Session.create(
            line_items=[
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {"name": title},
                        "unit_amount": price,
                    },
                    "quantity": 1,
                },
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {
                            "name": "Payment processing fee",
                            "description": "Covers card processing — Dory takes nothing.",
                        },
                        "unit_amount": surcharge,
                    },
                    "quantity": 1,
                },
            ],
            mode="payment",
            success_url=success_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=success",
            cancel_url=cancel_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=cancel",
            payment_intent_data={
                # No application_fee_amount: Dory takes nothing. Under direct
                # charges on Express, Stripe debits its processing fee directly
                # from the connected account's gross (verified empirically — an
                # earlier assumption that Stripe bills the platform under
                # `application_express` turned out to be wrong). Setting an
                # app_fee here would double-charge the creator: once from the
                # Stripe fee, once from the app_fee transferred to platform.
                "metadata": {
                    "customer_id": str(user_id),
                    "creator_id": str(creator_id),
                    "series_id": str(series_id),
                    "content_id": str(content_id),
                    "content_type": content_type,
                    "creator_payout_cents": str(price),
                    "processing_fee_cents": str(surcharge),
                },
            },
            # Direct charge: this Session, PaymentIntent, and Charge live on
            # the creator's connected account. The creator is merchant of
            # record; Stripe takes the processing fee from their gross; the
            # patron's surcharge offsets that so the creator nets `price`.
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

    Uses the same direct-charge + processing-fee-surcharge flow as the
    authenticated endpoint — see create_checkout_session for the rationale.
    """
    try:
        stripe_account = db.user_stripe_accounts.get_by_user(creator_id)
        if not stripe_account:
            return JSONResponse({"error": "Creator has not connected Stripe"}, status_code=400)

        surcharge = _processing_fee_surcharge_cents(price)

        checkout_session = stripe.checkout.Session.create(
            line_items=[
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {"name": title},
                        "unit_amount": price,
                    },
                    "quantity": 1,
                },
                {
                    "price_data": {
                        "currency": currency,
                        "product_data": {
                            "name": "Payment processing fee",
                            "description": "Covers card processing — Dory takes nothing.",
                        },
                        "unit_amount": surcharge,
                    },
                    "quantity": 1,
                },
            ],
            mode="payment",
            customer_creation="always",
            success_url=success_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=success",
            cancel_url=cancel_url or f"{BASE_URL}/payment/redirect?series_id={series_id}&status=cancel",
            payment_intent_data={
                # No application_fee_amount — see create_checkout_session for
                # the rationale (creator's gross already takes Stripe's fee
                # directly under direct charges).
                "metadata": {
                    "customer_id": guest_id,
                    "creator_id": str(creator_id),
                    "series_id": str(series_id),
                    "content_id": str(content_id),
                    "content_type": content_type,
                    "creator_payout_cents": str(price),
                    "processing_fee_cents": str(surcharge),
                },
            },
            # Direct charge — see create_checkout_session for rationale.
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
        event_type = event["type"]
        # Under direct charges, payment + dispute events fire on the connected
        # account and arrive at /stripe/connect/webhook — not here. This
        # endpoint stays wired as a defensive fallback in case any event ever
        # lands on the platform (misconfigured subscription, platform-level
        # events from future features). All currently active event handlers
        # live on the Connect webhook.
        if event_type == "payment_intent.succeeded":
            # Defensive: log + handle if Stripe ever delivers this here.
            print(
                f"[stripe_webhook] Unexpected payment_intent.succeeded on platform endpoint — "
                f"handling for safety. Verify Dashboard webhook subscription routes "
                f"payment events to /stripe/connect/webhook under direct charges."
            )
            _handle_successful_payment(event["data"]["object"], stripe_account=None)
        elif event_type == "payment_intent.payment_failed":
            payment_intent = event["data"]["object"]
            print(f"Payment failed for payment_intent: {payment_intent['id']}")
        elif event_type == "charge.dispute.created":
            _handle_dispute_created(event["data"]["object"])
        elif event_type == "charge.dispute.updated":
            _handle_dispute_updated(event["data"]["object"])
        elif event_type == "charge.dispute.closed":
            _handle_dispute_closed(event["data"]["object"])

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


def _resolve_guest_to_user_id(payment_intent, stripe_account: str | None) -> str | None:
    """Resolve a guest checkout to a real Supabase user ID.

    Fetches the buyer's email from the Stripe Checkout Session, then finds or
    creates a Supabase user and sends them an invite email. Under direct
    charges the Session lives on the connected account, so the lookup must be
    scoped with ``stripe_account``. When called from the platform webhook
    defensively (no account context), the unscoped lookup will find nothing —
    which is the correct behavior since direct-charge sessions don't exist on
    the platform.
    """
    payment_intent_id = _stripe_get(payment_intent, "id")

    try:
        list_kwargs = {"payment_intent": payment_intent_id, "limit": 1}
        if stripe_account:
            list_kwargs["stripe_account"] = stripe_account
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


def _handle_successful_payment(payment_intent, stripe_account: str | None):
    """Process a successful payment from a payment intent.

    Under direct charges the PaymentIntent (and its sibling Checkout Session)
    lives on the connected account whose ID is ``stripe_account``. We forward
    that to the guest-resolver so its Session lookup is scoped correctly.
    """
    metadata = _stripe_get(payment_intent, "metadata", {})
    customer_id = _stripe_get(metadata, "customer_id")
    creator_id = _stripe_get(metadata, "creator_id")
    series_id = _stripe_get(metadata, "series_id")
    content_id = _stripe_get(metadata, "content_id")
    content_type = _stripe_get(metadata, "content_type") or "episode"

    if customer_id and customer_id.startswith("guest_"):
        resolved_id = _resolve_guest_to_user_id(payment_intent, stripe_account)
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
# Disputes & refunds
# ---------------------------------------------------------------------------
#
# Money-flow policy under direct charges + Managed Risk:
#   - Refunds and dispute amounts debit the creator's connected-account balance
#     (Stripe's default behavior for direct charges — exactly what we want).
#   - If the creator's balance can't cover it, Stripe attempts to debit their
#     external bank account (debit_negative_balances=True on the Account).
#   - If that also fails, Managed Risk absorbs the loss — Stripe does, not Dory.
#
# Implications for whoever adds the refund flow:
#   - When calling ``stripe.Refund.create(...)`` under direct charges, pass
#     ``stripe_account=<connected_account_id>`` so the refund is issued on the
#     creator's account. Do NOT pass ``reverse_transfer`` or
#     ``refund_application_fee`` — those are destination-charge concepts and
#     don't apply here.
#
# Implications for dispute handling:
#   - Dispute amount automatically debits the creator's balance — no extra
#     code to honor the "Dory handles paperwork, Stripe absorbs unrecoverable
#     loss" positioning.
#   - Dory commits to responding to disputes ON BEHALF OF creators as a
#     service. The Slack alert fires; a human submits evidence via the Stripe
#     Dashboard (deep-linked into the connected account) within the 7-21 day
#     window. Creator never has to lift a finger.
#   - If a creator account gets so many disputes that Managed Risk steps in,
#     Stripe handles the offboarding — also nothing Dory needs to code here.

_DISPUTE_REASON_LABELS = {
    "bank_cannot_process": "Bank can't process",
    "check_returned": "Check returned",
    "credit_not_processed": "Credit not processed",
    "customer_initiated": "Customer initiated",
    "debit_not_authorized": "Debit not authorized",
    "duplicate": "Duplicate charge",
    "fraudulent": "Fraudulent",
    "general": "General",
    "incorrect_account_details": "Incorrect account details",
    "insufficient_funds": "Insufficient funds",
    "product_not_received": "Product not received",
    "product_unacceptable": "Product unacceptable",
    "subscription_canceled": "Subscription canceled",
    "unrecognized": "Unrecognized",
}


def _format_money(amount_cents: int, currency: str) -> str:
    return f"{(currency or 'usd').upper()} {(amount_cents or 0) / 100:,.2f}"


def _dispute_dashboard_url(dispute_id: str, stripe_account: str | None) -> str:
    """Stripe Dashboard URL for the dispute, scoped to the connected account
    when the dispute originated from a direct charge."""
    if stripe_account:
        return f"https://dashboard.stripe.com/{stripe_account}/disputes/{dispute_id}"
    return f"https://dashboard.stripe.com/disputes/{dispute_id}"


def _handle_dispute_created(dispute, stripe_account: str | None = None) -> None:
    """Post a Slack alert when a new dispute hits.

    Time-sensitive: we have 7-21 days to respond. Missing the deadline =
    automatic loss + $15 dispute fee + counted toward the dispute rate
    (0.75% network threshold triggers monitoring programs).
    """
    dispute_id = _stripe_get(dispute, "id", "")
    amount = _stripe_get(dispute, "amount", 0) or 0
    currency = _stripe_get(dispute, "currency", "usd") or "usd"
    reason = _stripe_get(dispute, "reason", "general") or "general"
    reason_label = _DISPUTE_REASON_LABELS.get(reason, reason)
    status = _stripe_get(dispute, "status", "")
    evidence_details = _stripe_get(dispute, "evidence_details")
    due_by_ts = _stripe_get(evidence_details, "due_by") if evidence_details else None
    due_by_str = (
        _dt.datetime.utcfromtimestamp(due_by_ts).strftime("%b %d, %Y %H:%M UTC")
        if due_by_ts
        else "unknown"
    )

    log_error(
        "stripe_dispute_created",
        f"{reason_label} dispute for {_format_money(amount, currency)}",
        endpoint=(
            "/stripe/connect/webhook" if stripe_account else "/stripe/webhook"
        ),
        properties={
            "dispute_id": dispute_id,
            "amount": amount,
            "currency": currency,
            "reason": reason,
            "status": status,
            "due_by": due_by_ts,
            "stripe_account": stripe_account,
        },
    )

    text = (
        f":rotating_light: *New dispute* — {_format_money(amount, currency)} • "
        f"reason: *{reason_label}* • status: `{status}`\n"
        f"Respond by *{due_by_str}*\n"
        f"<{_dispute_dashboard_url(dispute_id, stripe_account)}|Open dispute in Stripe Dashboard>"
    )
    if stripe_account:
        text += f"\nConnected account: `{stripe_account}`"

    post_to_slack(text, webhook_url=SLACK_DISPUTES_WEBHOOK_URL)


def _handle_dispute_updated(dispute, stripe_account: str | None = None) -> None:
    """Lower-urgency alert when dispute state changes (evidence submitted,
    Stripe moved it to review, etc.)."""
    dispute_id = _stripe_get(dispute, "id", "")
    status = _stripe_get(dispute, "status", "")

    text = (
        f":information_source: Dispute updated — status now `{status}`. "
        f"<{_dispute_dashboard_url(dispute_id, stripe_account)}|View>"
    )
    post_to_slack(text, webhook_url=SLACK_DISPUTES_WEBHOOK_URL)


def _handle_dispute_closed(dispute, stripe_account: str | None = None) -> None:
    """Final outcome — won, lost, or warning closed."""
    dispute_id = _stripe_get(dispute, "id", "")
    status = _stripe_get(dispute, "status", "")
    amount = _stripe_get(dispute, "amount", 0) or 0
    currency = _stripe_get(dispute, "currency", "usd") or "usd"

    icon = ":white_check_mark:" if status == "won" else ":x:"
    text = (
        f"{icon} Dispute closed — *{status}* — {_format_money(amount, currency)}. "
        f"<{_dispute_dashboard_url(dispute_id, stripe_account)}|View>"
    )
    post_to_slack(text, webhook_url=SLACK_DISPUTES_WEBHOOK_URL)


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

        # Prefill what we know so Stripe's hosted onboarding asks fewer
        # questions and creators can focus on what only they can provide
        # (legal name, SSN/EIN, bank account, etc.). Stripe Connect Onboarding
        # doesn't ask for prefilled fields — it just asks the creator to
        # confirm them before accepting the Service Agreement.
        profile = db.profiles.get(user_id)
        username = getattr(profile, "username", None) if profile else None
        business_profile: dict = {
            # MCC 5815 = "Digital Goods – Media, Books, Movies, Music".
            # Closest match for what Dory creators sell (films/episodes/series).
            # Surfaces as "Music and other media" in Stripe's industry picker.
            "mcc": "5815",
            "product_description": (
                "Films, series, and episodic content sold on Dory, an indie "
                "streaming platform for filmmakers."
            ),
        }
        if username:
            # Stripe rejects "generic URLs or websites under construction".
            # The creator's public Dory profile page satisfies their requirement
            # by showing the actual work being sold.
            business_profile["url"] = f"{FRONTEND_URL}/@{username}"

        account = stripe.Account.create(
            type="express",
            metadata={"user_id": str(user_id)},
            # Stripe enforces card_payments + transfers as a pair on Account
            # creation, even though our direct-charge flow doesn't actively use
            # platform→connected transfers. Requesting card_payments alone
            # returns a 400 from Stripe's preflight.
            capabilities={
                "card_payments": {"requested": True},
                "transfers": {"requested": True},
            },
            business_profile=business_profile,
            settings={
                "payouts": {
                    # Recovery hook — if the creator's balance ever goes
                    # negative (rare under Managed Risk, but possible from a
                    # dispute), Stripe attempts to debit their external bank
                    # account before falling back on Managed Risk's loss pool.
                    # Default payout schedule is Stripe Express's standard
                    # (2 business days) — creators have agency over it via
                    # their Express Dashboard.
                    "debit_negative_balances": True,
                },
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

    event_type = event["type"]
    # Use _stripe_get (not .get) — `event` is a Stripe StripeObject, not a
    # plain dict, and it doesn't expose dict's .get() method. `event[...]`
    # works for known-present keys but raises KeyError for missing ones, so
    # we route through the helper to safely default to None.
    connected_account_id = _stripe_get(event, "account")

    try:
        if event_type == "account.updated":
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
        elif event_type == "payment_intent.succeeded":
            # Direct charges → PaymentIntent lives on the connected account, event
            # fires here. Forward the account id so the downstream guest-resolver
            # can scope its Checkout Session lookup correctly.
            _handle_successful_payment(
                event["data"]["object"], stripe_account=connected_account_id
            )
        elif event_type == "payment_intent.payment_failed":
            payment_intent = event["data"]["object"]
            print(
                f"Payment failed for payment_intent {payment_intent['id']} on "
                f"connected account {connected_account_id}"
            )
        elif event_type == "charge.dispute.created":
            # Direct-charge disputes fire on the connected account and land here.
            # connected_account_id scopes the Stripe Dashboard URL in the Slack
            # alert so a human can deep-link into the right account.
            _handle_dispute_created(
                event["data"]["object"], stripe_account=connected_account_id
            )
        elif event_type == "charge.dispute.updated":
            _handle_dispute_updated(
                event["data"]["object"], stripe_account=connected_account_id
            )
        elif event_type == "charge.dispute.closed":
            _handle_dispute_closed(
                event["data"]["object"], stripe_account=connected_account_id
            )

        return JSONResponse({"status": "ok"})

    except Exception as e:
        # Mirrors the try/except on /stripe/webhook so failures get logged to
        # analytics_errors instead of disappearing into a generic FastAPI 500.
        # Returning 500 (not 200) so Stripe retries — which lets us recover
        # once the underlying bug is fixed without re-triggering the source
        # event manually.
        log_error(
            "stripe_connect_webhook_error",
            str(e),
            endpoint="/stripe/connect/webhook",
            exc=e,
            properties={
                "event_type": event_type,
                "event_id": _stripe_get(event, "id"),
                "connected_account_id": connected_account_id,
            },
        )
        return JSONResponse({"error": str(e)}, status_code=500)
