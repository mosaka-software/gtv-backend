from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["profiles"])


def _to_dict(obj):
    if isinstance(obj, list):
        return [vars(o) for o in obj]
    return vars(obj)


@router.post("/profiles")
def create_profile(user_id: str = Depends(get_current_user)):
    """Create a profile during onboarding. user_id comes from JWT."""
    profile = db.profiles.create(user_id=user_id)
    return _to_dict(profile)


@router.get("/profiles")
def get_profile(user_id: str = Depends(get_current_user)):
    """Get the authenticated user's profile."""
    profile = db.profiles.get(user_id)
    if not profile:
        return JSONResponse({"error": "Profile not found"}, status_code=404)
    return _to_dict(profile)


@router.put("/profiles")
async def update_profile(request: Request, user_id: str = Depends(get_current_user)):
    """Update the authenticated user's profile. Accepts JSON body with fields to update."""
    profile = db.profiles.get(user_id)
    if not profile:
        return JSONResponse({"error": "Profile not found"}, status_code=404)
    fields = await request.json()
    if not fields:
        return _to_dict(profile)
    profile = db.profiles.update(user_id, **fields)
    return _to_dict(profile)
