from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import ProfileResponse, PublicProfileResponse, PublicSeriesItem, UpdateProfileBody
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["profiles"])


@router.get("/profiles/public/{username}", response_model=PublicProfileResponse)
def get_public_profile(username: str):
    """Get a creator's public profile by username. No auth required.
    Returns profile fields plus all active series with display info."""
    profile = db.profiles.get_by_username(username)
    if not profile:
        return JSONResponse({"error": "Profile not found"}, status_code=404)

    # Fetch active series for this creator
    all_series = db.series.list_by_owner(profile.user_id)
    active_series = [s for s in all_series if s.status == "active"]

    series_items = []
    for s in active_series:
        display = db.series_display.get_by_series(s.id)
        series_items.append(PublicSeriesItem(
            id=s.id,
            title=s.title,
            slug=getattr(s, "slug", None),
            description=s.description,
            template=display.template if display else None,
            cover_url=display.cover_url if display else None,
            status=s.status,
        ))

    return PublicProfileResponse(
        username=profile.username,
        bio=getattr(profile, "bio", None),
        avatar_url=getattr(profile, "avatar_url", None),
        social_links=getattr(profile, "social_links", {}),
        profile_sections=getattr(profile, "profile_sections", []),
        series=series_items,
    )


@router.get("/profiles/by-owner/{user_id}", response_model=PublicProfileResponse)
def get_public_profile_by_owner(user_id: str):
    """Get a creator's public profile by their user_id. No auth required.
    Used by series pages to display creator info when only owner_id is known."""
    profile = db.profiles.get(user_id)
    if not profile or not getattr(profile, "username", None):
        return JSONResponse({"error": "Profile not found"}, status_code=404)

    all_series = db.series.list_by_owner(user_id)
    active_series = [s for s in all_series if s.status == "active"]

    series_items = []
    for s in active_series:
        display = db.series_display.get_by_series(s.id)
        series_items.append(PublicSeriesItem(
            id=s.id,
            title=s.title,
            slug=getattr(s, "slug", None),
            description=s.description,
            template=display.template if display else None,
            cover_url=display.cover_url if display else None,
            status=s.status,
        ))

    return PublicProfileResponse(
        username=profile.username,
        bio=getattr(profile, "bio", None),
        avatar_url=getattr(profile, "avatar_url", None),
        social_links=getattr(profile, "social_links", {}),
        profile_sections=getattr(profile, "profile_sections", []),
        series=series_items,
    )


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
