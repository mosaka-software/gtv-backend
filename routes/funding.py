"""Sow Fund Radar — funding-newsletter intake.

Public survey submission (dory.world/funding), dashboard-password export for the matching
pipeline, and tokenized confirm / unsubscribe / delete paths (double-opt-in + privacy promise).
Demographics (survey field 15) are consent-gated: rejected unless consent_demographics=true,
and never stored without consent.
"""
import hashlib
import hmac
import logging
import os
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import FundingProfileCreate, FundingProfileResponse
from utils.email import send_funding_confirmation_email

logger = logging.getLogger(__name__)

router = APIRouter(tags=["funding"])

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------


def _verify_dashboard_password(request: Request) -> bool:
    expected = os.getenv("DASHBOARD_PASSWORD", "")
    provided = request.headers.get("X-Dashboard-Password", "")
    return bool(expected and provided == expected)


def _make_token(email: str) -> str:
    """Stable per-email token for confirm/unsubscribe/delete links.
    HMAC(email, FUNDING_TOKEN_SECRET). Set the secret in the backend env."""
    secret = os.getenv("FUNDING_TOKEN_SECRET", "")
    return hmac.new(secret.encode(), email.lower().strip().encode(), hashlib.sha256).hexdigest()[:32]


def _verify_token(email: str, token: str) -> bool:
    return bool(token) and hmac.compare_digest(_make_token(email), token)


# ---------------------------------------------------------------------------
# Public — submit the funding survey
# ---------------------------------------------------------------------------


@router.post("/funding/profiles", status_code=201)
def create_funding_profile(body: FundingProfileCreate):
    """Create/upsert a funding-newsletter profile by email. No auth. Consent-gates
    demographics and fires a double-opt-in confirmation email (best-effort)."""
    email = body.email.lower().strip()

    # Consent gate (survey field 15 — protected attributes). Never guess, never store
    # demographics without explicit consent.
    if body.demographics and not body.consent_demographics:
        return JSONResponse(
            {"error": "demographics require consent_demographics=true"}, status_code=400
        )

    fields = body.model_dump()
    fields["email"] = email
    if not body.consent_demographics:
        fields["demographics"] = []

    try:
        row = db.funding_profiles.upsert_by_email(**fields)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)}, status_code=500)

    # Double-opt-in: send confirmation email. Best-effort — a mail failure must not
    # fail the signup (the profile is saved with email_confirmed=false).
    try:
        token = _make_token(email)
        confirm_url = f"{FRONTEND_URL}/funding/confirm?e={quote(email)}&t={token}"
        send_funding_confirmation_email(email, confirm_url)
    except Exception as exc:  # noqa: BLE001
        logger.warning("funding confirmation email failed for %s: %s", email, exc)

    return {"id": row.id}


# ---------------------------------------------------------------------------
# Public tokenized — confirm double-opt-in / unsubscribe / delete
# ---------------------------------------------------------------------------


@router.get("/funding/profiles/confirm")
def confirm_funding_email(e: str, t: str):
    """Confirm double-opt-in via the tokenized link in the confirmation email."""
    email = e.lower().strip()
    if not _verify_token(email, t):
        return JSONResponse({"error": "Invalid token"}, status_code=403)
    db.funding_profiles.set_confirmed(email)
    return {"success": True}


@router.put("/funding/profiles/unsubscribe")
def unsubscribe_funding(e: str, t: str):
    """Unsubscribe via the tokenized footer link (sets status=unsubscribed)."""
    email = e.lower().strip()
    if not _verify_token(email, t):
        return JSONResponse({"error": "Invalid token"}, status_code=403)
    db.funding_profiles.set_status(email, "unsubscribed")
    return {"success": True}


@router.delete("/funding/profiles")
def delete_funding_profile(e: str, t: str):
    """Hard-delete on request via the tokenized footer link (privacy promise)."""
    email = e.lower().strip()
    if not _verify_token(email, t):
        return JSONResponse({"error": "Invalid token"}, status_code=403)
    db.funding_profiles.delete_by_email(email)
    return {"success": True}


# ---------------------------------------------------------------------------
# Dashboard (password-protected) — export for the matching pipeline
# ---------------------------------------------------------------------------


@router.get("/funding/profiles", response_model=list[FundingProfileResponse])
def list_funding_profiles(request: Request, since_ts: int | None = None):
    """Full export for the learning-plane matcher. Requires dashboard password.
    Optional ?since_ts= returns only profiles created at/after that epoch second."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    entries = db.funding_profiles.list_all(since_ts=since_ts)
    return [FundingProfileResponse(**vars(e)) for e in entries]
