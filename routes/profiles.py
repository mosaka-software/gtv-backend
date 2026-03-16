from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import ProfileResponse, UpdateProfileBody
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["profiles"])


@router.post("/profiles", response_model=ProfileResponse)
def create_profile(user_id: str = Depends(get_current_user)):
    """Create a profile during onboarding. user_id comes from JWT."""
    profile = db.profiles.create(user_id=user_id)
    return ProfileResponse(**vars(profile))


@router.get("/profiles", response_model=ProfileResponse)
def get_profile(user_id: str = Depends(get_current_user)):
    """Get the authenticated user's profile."""
    profile = db.profiles.get(user_id)
    if not profile:
        return JSONResponse({"error": "Profile not found"}, status_code=404)
    return ProfileResponse(**vars(profile))


@router.put("/profiles", response_model=ProfileResponse)
def update_profile(body: UpdateProfileBody, user_id: str = Depends(get_current_user)):
    """Update the authenticated user's profile."""
    profile = db.profiles.get(user_id)
    if not profile:
        return JSONResponse({"error": "Profile not found"}, status_code=404)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return ProfileResponse(**vars(profile))
    profile = db.profiles.update(user_id, **fields)
    return ProfileResponse(**vars(profile))
