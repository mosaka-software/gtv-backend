import os

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import (
    WhitelistCheckResponse,
    WhitelistEntryResponse,
    WaitlistEntryResponse,
    AddToWhitelistBody,
    JoinWaitlistBody,
)
from utils.jwt_auth import get_current_user, _auth_client

router = APIRouter(tags=["whitelist"])


def _verify_dashboard_password(request: Request) -> bool:
    expected = os.getenv("DASHBOARD_PASSWORD", "")
    provided = request.headers.get("X-Dashboard-Password", "")
    return bool(expected and provided == expected)


# ---------------------------------------------------------------------------
# Public — join filmmaker waitlist
# ---------------------------------------------------------------------------


@router.post("/waitlist", status_code=201)
def join_waitlist(body: JoinWaitlistBody):
    """Add an email to the filmmaker waitlist. No auth required."""
    try:
        db.filmmaker_waitlist.add(body.email.lower().strip(), body.variant)
        return {"success": True}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# JWT — check if the authenticated user is whitelisted
# ---------------------------------------------------------------------------


@router.get("/whitelist/check", response_model=WhitelistCheckResponse)
def check_whitelist(user_id: str = Depends(get_current_user)):
    """Check if the current user has creator access."""
    # Fast path: check by user_id directly
    if db.creator_whitelist.is_whitelisted_by_user_id(user_id):
        return WhitelistCheckResponse(whitelisted=True)

    # Slower path: look up the user's email via Supabase admin and check by email.
    # This handles entries added before the user signed up.
    try:
        user_info = _auth_client.auth.admin.get_user_by_id(user_id)
        email = user_info.user.email if user_info and user_info.user else None
        if email and db.creator_whitelist.is_whitelisted_by_email(email):
            # Backfill the user_id so future checks are instant
            db.creator_whitelist.set_user_id_for_email(email, user_id)
            return WhitelistCheckResponse(whitelisted=True)
    except Exception:
        pass

    return WhitelistCheckResponse(whitelisted=False)


# ---------------------------------------------------------------------------
# Dashboard (password-protected) — manage whitelist and waitlist
# ---------------------------------------------------------------------------


@router.get("/whitelist", response_model=list[WhitelistEntryResponse])
def list_whitelist(request: Request):
    """List all whitelisted creator accounts. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    entries = db.creator_whitelist.list_all()
    return [WhitelistEntryResponse(**vars(e)) for e in entries]


@router.post("/whitelist", status_code=201)
def add_to_whitelist(body: AddToWhitelistBody, request: Request):
    """Add a user to the creator whitelist by email. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    email = body.email.lower().strip()

    # Try to find an existing Supabase user with this email so we can store their user_id
    user_id = None
    try:
        users_response = _auth_client.auth.admin.list_users()
        users = users_response if isinstance(users_response, list) else getattr(users_response, 'users', [])
        match = next((u for u in users if getattr(u, 'email', '') == email), None)
        if match:
            user_id = str(match.id)
    except Exception:
        pass

    db.creator_whitelist.add(email=email, user_id=user_id)
    return {"success": True}


@router.delete("/whitelist/{email}")
def remove_from_whitelist(email: str, request: Request):
    """Remove a user from the creator whitelist by email. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    db.creator_whitelist.remove_by_email(email.lower().strip())
    return {"success": True}


@router.get("/waitlist", response_model=list[WaitlistEntryResponse])
def list_waitlist(request: Request):
    """List all filmmaker waitlist entries. Requires dashboard password."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)
    entries = db.filmmaker_waitlist.list_all()
    return [WaitlistEntryResponse(**vars(e)) for e in entries]
