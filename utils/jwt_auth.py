"""FastAPI dependency for JWT authentication.

Verifies JWT tokens from Supabase Auth. If authentication fails, raises
HTTPException(401). If successful, returns the user_id string.

Token sources (checked in order):
1. Authorization: Bearer <token> header (mobile app)
2. access_token cookie (web app)
"""

import logging
import os

from fastapi import Depends, HTTPException, Request

from supabase import create_client

logger = logging.getLogger(__name__)

# Create Supabase client for JWT verification
_supabase_project_id = os.environ.get("SUPABASE_PROJECT_ID", "")
_supabase_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

if not _supabase_project_id or not _supabase_key:
    raise RuntimeError(
        "SUPABASE_PROJECT_ID and SUPABASE_SERVICE_ROLE_KEY environment variables must be set"
    )

_supabase_url = f"https://{_supabase_project_id}.supabase.co"
_auth_client = create_client(_supabase_url, _supabase_key)


def get_optional_user(request: Request) -> str | None:
    """FastAPI dependency that extracts and verifies the JWT token.

    Returns the user_id string on success, or None if not authenticated.
    Use this for endpoints that are public but can use auth context if available.
    """
    try:
        return get_current_user(request)
    except HTTPException:
        return None


def get_current_user(request: Request) -> str:
    """FastAPI dependency that extracts and verifies the JWT token.

    Returns the user_id string on success, raises HTTPException(401) on failure.
    """
    # Extract token: Authorization header first, then cookie fallback
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
    else:
        token = request.cookies.get("access_token")

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required: missing or invalid token",
        )

    try:
        user_response = _auth_client.auth.get_user(token)

        if not (user_response and user_response.user):
            raise HTTPException(
                status_code=401,
                detail="Authentication required: missing or invalid token",
            )

        return str(user_response.user.id)

    except HTTPException:
        raise
    except Exception:
        logger.exception("JWT verification failed")
        raise HTTPException(
            status_code=401,
            detail="Authentication required: missing or invalid token",
        )
