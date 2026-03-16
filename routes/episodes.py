import json
import traceback
from enum import Enum

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from app.dependencies import db, bunny
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["episodes"])


class Currency(str, Enum):
    USD = "usd"
    EUR = "eur"
    GBP = "gbp"
    CAD = "cad"
    AUD = "aud"
    JPY = "jpy"

    @classmethod
    def is_valid(cls, value: str) -> bool:
        return value in cls._value2member_map_


def _to_dict(obj):
    if isinstance(obj, list):
        return [vars(o) for o in obj]
    return vars(obj)


class CreateEpisodeBody(BaseModel):
    series_id: int
    title: str
    description: str
    bunny_id: str
    rank: int = 0
    price: Optional[int] = None
    currency: str = "usd"
    release_type: str = "immediate"
    release_params: dict = {}
    season: Optional[str] = None
    hidden: bool = False


@router.post("/episode")
def create_episode(body: CreateEpisodeBody):
    """Create a new episode and link it to a BunnyVideo.

    release_type: 'immediate', 'date', 'fundraise', or 'unreleased'
    release_params: dict with params for the release type
        - date: {"scheduled_release_ts": 1234567890}
        - fundraise: {"fundraise_amount": 5000} (cents)
    """
    try:
        if not Currency.is_valid(body.currency):
            return JSONResponse(
                {"error": f"Invalid currency. Must be one of: {[c.value for c in Currency]}"},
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
        print(f"ERROR in create_episode: {e}")
        print(traceback.format_exc())
        return JSONResponse({"error": str(e)}, status_code=500)


@router.put("/episode/{episode_id}")
async def update_episode(request: Request, episode_id: int):
    """Update an episode. Accepts JSON body with fields to update."""
    try:
        episode = db.episodes.get(episode_id)
    except IndexError:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    fields = await request.json()
    if not fields:
        return _to_dict(episode)

    updated = db.episodes.update(episode_id, **fields)
    return _to_dict(updated)


@router.delete("/episode/{episode_id}")
def delete_episode(episode_id: int):
    """Delete an episode and unlink any associated videos."""
    db.bunny_videos.clear_episode(episode_id)
    db.episodes.delete(episode_id)
    return ""


@router.get("/episodes/{series_id}")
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

    episodes_data = _to_dict(episodes_list)

    if user_id:
        accessible_ids = set(db.user_access.get_accessible_content_ids(user_id, series_id))
        for ep in episodes_data:
            ep["has_access"] = ep["id"] in accessible_ids

    return JSONResponse(episodes_data)


@router.get("/episode/stream/{episode_id}")
def get_episode_stream_url(
    episode_id: int,
    user_id: str = Depends(get_current_user),
):
    """Get the signed streaming URL for an episode."""
    try:
        episode = db.episodes.get(episode_id)
    except IndexError:
        return JSONResponse({"error": "Episode not found"}, status_code=404)

    if episode.price and not db.user_access.has_access(user_id, episode_id, "episode"):
        return JSONResponse({"error": "Access denied"}, status_code=403)

    bunny_video = db.bunny_videos.get_by_episode(episode_id)
    if not bunny_video:
        return JSONResponse({"error": "No video found for this episode"}, status_code=404)

    stream_url = bunny.signed_stream_url(bunny_video.bunny_id)
    return JSONResponse({"url": stream_url})
