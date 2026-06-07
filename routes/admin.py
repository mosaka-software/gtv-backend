"""Dashboard admin actions that need the service-role key.

Gated by the same X-Dashboard-Password header as the whitelist/waitlist routes.
Currently: look up a user by username and hard-delete them from auth.users.

Deletion relies on the ON DELETE rules set in migration 009 — removing the
auth.users row cascades content/access away and nulls analytics links. Users
with any transaction history are refused (RESTRICT), so they're never deleted
out from under financial records.
"""

import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from utils.jwt_auth import _auth_client

router = APIRouter(prefix="/admin", tags=["admin"])


def _verify_dashboard_password(request: Request) -> bool:
    expected = os.getenv("DASHBOARD_PASSWORD", "")
    provided = request.headers.get("X-Dashboard-Password", "")
    return bool(expected and provided == expected)


def _count(table: str, column: str, value) -> int:
    """Count rows in `table` where `column` == value."""
    try:
        result = (
            db.client.table(table)
            .select("id", count="exact")
            .eq(column, value)
            .execute()
        )
        return result.count or 0
    except Exception:
        # A missing table/column shouldn't break the whole preview.
        return 0


def _user_email(user_id: str) -> str | None:
    try:
        info = _auth_client.auth.admin.get_user_by_id(user_id)
        return info.user.email if info and info.user else None
    except Exception:
        return None


def _transaction_count(user_id: str) -> int:
    """Transactions where the user is the buyer or the seller.

    Note: this assumes a series's transactions always carry creator_id = the
    series owner. If that ever stops holding, a "non-blocked" user whose series
    has transactions would instead trip the transactions.series_id RESTRICT at
    delete time — which rolls back atomically (safe) but surfaces as a raw 500
    rather than this clean block.
    """
    return _count("transactions", "customer_id", user_id) + _count(
        "transactions", "creator_id", user_id
    )


def _episode_count_for_owner(user_id: str) -> int:
    """Episodes inside the user's series — these cascade away with the series."""
    try:
        series = (
            db.client.table("series")
            .select("id")
            .eq("owner_id", user_id)
            .execute()
        )
        ids = [row["id"] for row in (series.data or [])]
        if not ids:
            return 0
        result = (
            db.client.table("episodes")
            .select("id", count="exact")
            .in_("series_id", ids)
            .execute()
        )
        return result.count or 0
    except Exception:
        return 0


@router.get("/users/lookup")
def lookup_user(request: Request, username: str):
    """Resolve a username to a user and preview everything that deletion touches.

    No mutations — this is the data behind the dashboard's confirm step.
    """
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    profile = db.profiles.get_by_username(username)
    if not profile:
        return JSONResponse(
            {"error": f"No profile found with username '{username}'."},
            status_code=404,
        )

    user_id = profile.user_id
    txn_count = _transaction_count(user_id)

    # Per-table reference counts shown to the human before they confirm.
    references = {
        "series (owned)": _count("series", "owner_id", user_id),
        "episodes (in owned series)": _episode_count_for_owner(user_id),
        "purchased access": _count("user_access", "user_id", user_id),
        "stripe accounts": _count("user_stripe_accounts", "user_id", user_id),
        "events (created)": _count("events", "creator_id", user_id),
        "event registrations": _count("event_registrations", "user_id", user_id),
        "analytics events": _count("analytics_events", "user_id", user_id),
        "analytics errors": _count("analytics_errors", "user_id", user_id),
    }

    return {
        "user_id": user_id,
        "username": profile.username,
        "email": _user_email(user_id),
        "transaction_count": txn_count,
        # Transactions use RESTRICT — any history blocks deletion.
        "blocked": txn_count > 0,
        "references": references,
    }


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, confirm_username: str):
    """Hard-delete a user from auth.users. Cascade (migration 009) clears the rest.

    Guards:
      - dashboard password
      - confirm_username must still match the user's current profile username
        (protects against a stale dashboard deleting the wrong account)
      - refuse if the user has any transactions
    """
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    profile = db.profiles.get(user_id)
    if not profile:
        return JSONResponse(
            {"error": f"No profile found for user_id '{user_id}'."},
            status_code=404,
        )

    if (profile.username or "") != confirm_username:
        return JSONResponse(
            {
                "error": "Username confirmation does not match the current profile. "
                "Refresh and try again."
            },
            status_code=409,
        )

    txn_count = _transaction_count(user_id)
    if txn_count > 0:
        return JSONResponse(
            {
                "error": f"User has {txn_count} transaction(s) and cannot be deleted "
                "automatically. Resolve their financial records first."
            },
            status_code=409,
        )

    email = _user_email(user_id)

    try:
        # Removing the auth.users row cascades everything else via migration 009.
        # should_soft_delete=False (hard delete) is the library default, but we
        # pass it explicitly so a version bump can't silently turn this into a
        # soft delete — which would leave the row in place and fire no cascades.
        _auth_client.auth.admin.delete_user(user_id, should_soft_delete=False)
    except Exception as e:
        return JSONResponse(
            {"error": f"Delete failed: {e}"}, status_code=500
        )

    return {"success": True, "deleted_user_id": user_id, "email": email}
