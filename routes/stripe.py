import math
import os
import traceback

import stripe
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from utils.jwt_auth import get_current_user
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

        application_fee = math.ceil(price * PLATFORM_FEE_PERCENT)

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

    except stripe.error.StripeError as e:
        print(f"Stripe error in create_checkout_session: {e}")
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        print(f"ERROR in create_checkout_session: {e}")
        print(traceback.format_exc())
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
    except stripe.error.SignatureVerificationError:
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
        print(f"ERROR in stripe_webhook: {e}")
        print(traceback.format_exc())
        return JSONResponse({"error": str(e)}, status_code=500)


def _handle_successful_payment(payment_intent: dict):
    """Process a successful payment from a payment intent."""
    metadata = payment_intent.get("metadata", {})
    customer_id = metadata.get("customer_id")
    creator_id = metadata.get("creator_id")
    series_id = metadata.get("series_id")
    content_id = metadata.get("content_id")
    content_type = metadata.get("content_type", "episode")

    stripe_transaction_id = payment_intent.get("id")
    amount = payment_intent.get("amount", 0)
    currency = payment_intent.get("currency", "usd")

    existing = db.transactions.get_by_stripe_id(stripe_transaction_id)
    if existing:
        return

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

    if content_type == "event":
        db.event_registrations.create_registration(
            event_id=int(content_id),
            user_id=customer_id,
            price_paid=amount,
            currency=currency,
            transaction_id=transaction.id,
        )
    else:
        db.user_access.grant_access(
            user_id=customer_id,
            series_id=series_id,
            content_id=content_id,
            content_type=content_type,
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

    except stripe.error.StripeError as e:
        print(f"Stripe error in create_connected_account: {e}")
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        print(f"ERROR in create_connected_account: {e}")
        print(traceback.format_exc())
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

    except stripe.error.StripeError as e:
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
    except stripe.error.StripeError as e:
        # Stripe API call failed — return cached DB values so the frontend
        # doesn't see a 500 (which also strips CORS headers via the unhandled-exception path).
        print(f"Stripe error fetching account {existing.stripe_account_id} for user {user_id}: {e}")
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
        print(f"ERROR in get_connect_status for user {user_id}: {e}")
        print(traceback.format_exc())
        return JSONResponse({"error": "Failed to retrieve Stripe account status"}, status_code=500)

    charges_enabled = account.get("charges_enabled", False)
    details_submitted = account.get("details_submitted", False)

    db.user_stripe_accounts.update_status(
        stripe_account_id=existing.stripe_account_id,
        onboarding_complete=details_submitted,
        charges_enabled=charges_enabled,
    )

    capabilities = account.get("capabilities", {})
    requirements = account.get("requirements", {})

    return ConnectStatusResponse(
        connected=True,
        stripe_account_id=existing.stripe_account_id,
        onboarding_complete=details_submitted,
        charges_enabled=charges_enabled,
        capabilities=StripeCapabilities(
            card_payments=capabilities.get("card_payments", "inactive"),
            transfers=capabilities.get("transfers", "inactive"),
        ),
        pending_requirements=requirements.get("currently_due", []),
        errors=requirements.get("errors", []),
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
    except stripe.error.SignatureVerificationError:
        return JSONResponse({"error": "Invalid signature"}, status_code=400)

    if event["type"] == "account.updated":
        account = event["data"]["object"]
        stripe_account_id = account["id"]
        charges_enabled = account.get("charges_enabled", False)
        details_submitted = account.get("details_submitted", False)

        db.user_stripe_accounts.update_status(
            stripe_account_id=stripe_account_id,
            onboarding_complete=details_submitted,
            charges_enabled=charges_enabled,
        )

        print(
            f"Connect account updated: {stripe_account_id} charges_enabled={charges_enabled} details_submitted={details_submitted}"
        )

    return JSONResponse({"status": "ok"})
