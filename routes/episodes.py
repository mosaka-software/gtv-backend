import json
import traceback

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from app.dependencies import db, bunny
from app.schemas import (
    Currency,
    CreateEpisodeBody,
    UpdateEpisodeBody,
    EpisodeResponse,
    EpisodeListItem,
    StreamUrlResponse,
)
from utils.jwt_auth import get_current_user, get_optional_user
from utils.error_logging import log_error

router = APIRouter(tags=["episodes"])


@router.post("/episode", status_code=201)
def create_episode(body: CreateEpisodeBody, user_id: str = Depends(get_current_user)):
    """Create a new episode and link it to a BunnyVideo.

    release_type: 'immediate', 'date', 'fundraise', or 'unreleased'
    release_params: dict with params for the release type
        - date: {"scheduled_release_ts": 1234567890}
        - fundraise: {"fundraise_amount": 5000} (cents)
    """
    try:
        series = db.series.get(body.series_id)
        if series.owner_id != user_id:
            return JSONResponse({"error": "Forbidden"}, status_code=403)

        if not Currency.is_valid(body.currency):
            return JSONResponse(
                {"error": f"Invalid currency. Must be one of: {[c.value for c in Currency]}"},
                status_code=400,
            )

        # Verify the bunny_videos row exists BEFORE creating the episode. A
        # stale or invalid bunny_id would otherwise produce an episode that can
        # never resolve a stream URL (the linking update is a silent no-op).
        bunny_video = db.bunny_videos.get_by_bunny_id(body.bunny_id)
        if not bunny_video:
            return JSONResponse(
                {"error": f"Unknown bunny_id {body.bunny_id} — upload the video first"},
                status_code=400,
            )

        episode = db.episodes.create_with_release(
            release_type=body.release_type,
            release_kwargs=body.release_params,
            series_id=body.series_id,
            title=body.title,
            description=body.description,
            rank=body.rank,
            price=body.price,
            currency=body.currency,
            season=body.season,
            hidden=body.hidden,
        )

        db.bunny_videos.update_by_bunny_id(body.bunny_id, episode_id=episode.id)
        return Response(status_code=201)
    except Exception as e:
        log_error(
            error_type="episode_create_error",
            error_message=str(e),
            endpoint="/episode",
            user_id=user_id,
            exc=e,
            properties={"series_id": body.series_id, "title": body.title},
        )
        return JSONResponse({"error": str(e)}, status_code=500)


@router.put("/episode/{episode_id}", response_model=EpisodeResponse)
def update_episode(episode_id: int, body: UpdateEpisodeBody, user_id: str = Depends(get_current_user)):
    """Update an episode. Only the series owner can update."""
    try:
        episode = db.episodes.get(episode_id)
    except IndexError:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    series = db.series.get(episode.series_id)
    if series.owner_id != user_id:
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return EpisodeResponse(**vars(episode))

    updated = db.episodes.update(episode_id, **fields)
    return EpisodeResponse(**vars(updated))


@router.delete("/episode/{episode_id}")
def delete_episode(episode_id: int, user_id: str = Depends(get_current_user)):
    """Soft-delete an episode by setting status to 'deleted'. Only the series owner can delete."""
    try:
        episode = db.episodes.get(episode_id)
    except IndexError:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    series = db.series.get(episode.series_id)
    if series.owner_id != user_id:
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    db.episodes.update(episode_id, status="deleted")
    return ""


@router.get("/episode/{episode_id}", response_model=EpisodeListItem)
def get_episode(
    episode_id: int,
    user_id: str | None = Depends(get_optional_user),
):
    """Get a single episode by id, with computed fundraise/release fields and
    (when authenticated) the caller's access status. Public — episode metadata
    is readable without auth. Hidden episodes only return to the series owner.

    Response shape mirrors items in ``/episodes/{series_id}`` so callers can
    handle a uniform Episode type regardless of which endpoint they hit.
    """
    try:
        episode = db.episodes.get(episode_id)
    except IndexError:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    if getattr(episode, "status", "active") == "deleted":
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    series = db.series.get(episode.series_id)

    is_owner = user_id is not None and user_id == series.owner_id
    if episode.hidden and not is_owner:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    # Compute fundraise + release fields against the whole series context.
    # Reusing list_by_series keeps the shape identical to the list endpoint —
    # the alternative (per-episode enrichment) risks drift between the two.
    seasons_order = json.loads(series.seasons) if series.seasons else []
    series_total = db.transactions.get_series_total(episode.series_id)
    episodes_list, new_baseline = db.episodes.list_by_series(
        episode.series_id,
        seasons_order=seasons_order,
        fundraise_baseline=series.fundraise_baseline,
        series_total=series_total,
        include_hidden=True,
    )
    if new_baseline != series.fundraise_baseline:
        db.series.update(episode.series_id, fundraise_baseline=new_baseline)

    enriched = next((ep for ep in episodes_list if ep.id == episode_id), None)
    if enriched is None:
        # Episode was deleted or made invisible between the two reads.
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    d = vars(enriched)
    if user_id:
        accessible_ids = set(
            db.user_access.get_accessible_content_ids(user_id, episode.series_id)
        )
        d["has_access"] = episode_id in accessible_ids

    return EpisodeListItem(**d)


@router.get("/episodes/{series_id}", response_model=list[EpisodeListItem])
def get_episodes_by_series(
    series_id: int,
    user_id: str = Query(default=None),
    include_hidden: bool = Query(default=False),
):
    """Get all episodes for a specific series.

    Pass user_id to include access info. Pass include_hidden=true for creator view.
    """
    series = db.series.get(series_id)
    seasons_order = json.loads(series.seasons) if series.seasons else []
    series_total = db.transactions.get_series_total(series_id)

    episodes_list, new_baseline = db.episodes.list_by_series(
        series_id,
        seasons_order=seasons_order,
        fundraise_baseline=series.fundraise_baseline,
        series_total=series_total,
        include_hidden=include_hidden,
    )

    if new_baseline != series.fundraise_baseline:
        db.series.update(series_id, fundraise_baseline=new_baseline)

    accessible_ids = set()
    if user_id:
        accessible_ids = set(db.user_access.get_accessible_content_ids(user_id, series_id))

    items = []
    for ep in episodes_list:
        d = vars(ep)
        if user_id:
            d["has_access"] = ep.id in accessible_ids
        items.append(EpisodeListItem(**d))

    return items


@router.get("/episode/stream/{episode_id}", response_model=StreamUrlResponse)
def get_episode_stream_url(
    episode_id: int,
    user_id: str | None = Depends(get_optional_user),
):
    """Get the signed streaming URL for an episode.

    Free episodes (price=0/null) are accessible without authentication.
    Paid episodes require a valid JWT and purchase/ownership.
    """
    try:
        episode = db.episodes.get(episode_id)
    except IndexError:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    if episode.price:
        if not user_id:
            return JSONResponse({"error": "Authentication required"}, status_code=401)
        series = db.series.get(episode.series_id)
        is_owner = series.owner_id == user_id
        if not is_owner and not db.user_access.has_access(user_id, episode_id, "episode"):
            return JSONResponse({"error": "Access denied"}, status_code=403)

    bunny_video = db.bunny_videos.get_by_episode(episode_id)
    if not bunny_video:
        return JSONResponse({"error": "No video found for this episode"}, status_code=404)

    stream_url = bunny.signed_stream_url(bunny_video.bunny_id)
    return StreamUrlResponse(url=stream_url)
