import os

from fastapi import APIRouter, HTTPException, Request

from app.dependencies import db
from utils.jwt_auth import _auth_client
from utils.email import send_video_ready_email, send_video_failed_email

router = APIRouter(tags=["webhooks"])

_BUNNY_LIBRARY_ID = os.getenv("BUNNY_LIBRARY_ID")
_WEBHOOK_SECRET = os.getenv("BUNNY_WEBHOOK_SECRET", "")

# Bunny encoding status codes
_STATUS_FINISHED = 3
_STATUS_FAILED = 5


@router.post("/webhooks/bunny/{secret}")
async def bunny_video_encoded(secret: str, request: Request):
    """
    Receives Bunny.net Stream encoding completion webhooks.
    Configure in Bunny dashboard: Video Library → Webhooks → Notification URL
    URL format: https://your-api.com/webhooks/bunny/{BUNNY_WEBHOOK_SECRET}
    """
    if not _WEBHOOK_SECRET or secret != _WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")

    body = await request.json()
    library_id = body.get("VideoLibraryId")
    video_guid = body.get("VideoGuid")
    status_code = body.get("Status")

    if str(library_id) != str(_BUNNY_LIBRARY_ID):
        raise HTTPException(status_code=400, detail="Library ID mismatch")

    if status_code == _STATUS_FINISHED:
        processing_status = "ready"
    elif status_code == _STATUS_FAILED:
        processing_status = "failed"
    else:
        # Intermediate statuses (queued, encoding in progress) — acknowledge and ignore
        return {"ok": True}

    db.bunny_videos.update_by_bunny_id(video_guid, processing_status=processing_status)

    _send_notification(video_guid, processing_status)

    return {"ok": True}


def _send_notification(video_guid: str, processing_status: str):
    try:
        bunny_video = db.bunny_videos.get_by_bunny_id(video_guid)
        if not bunny_video or not bunny_video.uploader_user_id:
            return

        user_info = _auth_client.auth.admin.get_user_by_id(bunny_video.uploader_user_id)
        email = user_info.user.email if user_info and user_info.user else None
        if not email:
            return

        episode = db.episodes.get(bunny_video.episode_id) if bunny_video.episode_id else None
        series = db.series.get(episode.series_id) if episode else None
        video_title = episode.title if episode else "Your video"
        series_slug = series.slug if series else None

        if processing_status == "ready":
            send_video_ready_email(email, video_title, series_slug)
        else:
            send_video_failed_email(email, video_title)

    except Exception as e:
        print(f"[Webhook] Email notification failed for {video_guid}: {e}")
