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
import time
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import (
    FundingCorrectionCreate,
    FundingCorrectionResponse,
    FundingMatchesBatch,
    FundingMatchResponse,
    FundingOpportunityCreate,
    FundingOpportunityResponse,
    FundingOpportunityUpdate,
    FundingProfileCreate,
    FundingProfileResponse,
)
from utils.email import send_funding_confirmation_email

logger = logging.getLogger(__name__)

router = APIRouter(tags=["funding"])

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")
VALID_CORRECTION_ACTIONS = {"approve", "reject", "boost", "pin"}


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
        # URL-encode the email so '+' aliases (Gmail) survive the query string —
        # a raw '+' decodes to a space on the other end and breaks token verification.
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


# ---------------------------------------------------------------------------
# Opportunities (dashboard-password) — the corpus review surface
# ---------------------------------------------------------------------------


@router.get("/funding/opportunities", response_model=list[FundingOpportunityResponse])
def list_funding_opportunities(request: Request, status: str | None = None):
    """List opportunities, optionally filtered by ?status= (needs_review|active|expired).
    Requires dashboard password. This is both the review-page feed and the matcher's source."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    rows = db.funding_opportunities.list_filtered(status)
    return [FundingOpportunityResponse(**vars(o)) for o in rows]


@router.post("/funding/opportunities", status_code=201)
def create_funding_opportunity(body: FundingOpportunityCreate, request: Request):
    """Create an opportunity (hand-add or scout push). Always lands as needs_review —
    verification is a separate, deliberate step. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    fields = body.model_dump()
    fields["status"] = "needs_review"
    fields["verified_ts"] = 0
    row = db.funding_opportunities.create(**fields)
    return {"id": row.id}


@router.put("/funding/opportunities/{opp_id}", response_model=FundingOpportunityResponse)
def update_funding_opportunity(opp_id: int, body: FundingOpportunityUpdate, request: Request):
    """Edit attributes and/or verify. Flipping status→active stamps verified_ts (making the
    opportunity matchable) unless an explicit verified_ts is supplied. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    existing = db.funding_opportunities.get_or_none(opp_id)
    if not existing:
        return JSONResponse({"error": "Not found"}, status_code=404)
    fields = body.model_dump(exclude_unset=True)
    if fields.get("status") == "active" and not fields.get("verified_ts"):
        fields["verified_ts"] = int(time.time())
    if not fields:
        return FundingOpportunityResponse(**vars(existing))
    updated = db.funding_opportunities.update(opp_id, **fields)
    return FundingOpportunityResponse(**vars(updated))


@router.delete("/funding/opportunities/{opp_id}")
def delete_funding_opportunity(opp_id: int, request: Request):
    """Delete an opportunity. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    db.funding_opportunities.delete(opp_id)
    return {"success": True}


# ---------------------------------------------------------------------------
# Matches + corrections (dashboard-password) — the learning loop
# ---------------------------------------------------------------------------


@router.post("/funding/matches", status_code=201)
def push_funding_matches(body: FundingMatchesBatch, request: Request):
    """Upsert a batch of proposed matches for a cycle (the matcher pushes here).
    Upsert-by-(cycle, profile_id, opportunity_id) so re-running a cycle overwrites.
    Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    rows = [{**m.model_dump(), "cycle": body.cycle} for m in body.matches]
    saved = db.funding_matches.upsert_batch(rows)
    return {"upserted": len(saved)}


@router.get("/funding/matches", response_model=list[FundingMatchResponse])
def list_funding_matches(request: Request, cycle: str | None = None):
    """List proposed matches for review, for a cycle (defaults to the latest).
    Requires dashboard password. Feeds the match-review dashboard."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    target = cycle or db.funding_matches.latest_cycle()
    if not target:
        return []
    rows = db.funding_matches.list_by_cycle(target)
    return [FundingMatchResponse(**vars(m)) for m in rows]


@router.post("/funding/corrections", status_code=201)
def create_funding_correction(body: FundingCorrectionCreate, request: Request):
    """Record one correction (approve/reject/boost/pin + reason code). APPEND-ONLY —
    this is the seed training corpus; never edited. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    if body.action not in VALID_CORRECTION_ACTIONS:
        return JSONResponse(
            {"error": f"action must be one of {sorted(VALID_CORRECTION_ACTIONS)}"},
            status_code=400,
        )
    row = db.funding_corrections.create(**body.model_dump())
    return {"id": row.id}


@router.get("/funding/corrections", response_model=list[FundingCorrectionResponse])
def list_funding_corrections(request: Request, since_ts: int | None = None):
    """Export corrections for rubric updates. Optional ?since_ts=. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    rows = db.funding_corrections.list_since(since_ts=since_ts)
    return [FundingCorrectionResponse(**vars(c)) for c in rows]
