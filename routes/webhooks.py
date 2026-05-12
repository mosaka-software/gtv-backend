import hashlib
import hmac
import json
import os

from fastapi import APIRouter, HTTPException, Request

from app.dependencies import db
from utils.jwt_auth import _auth_client
from utils.email import send_video_ready_email, send_video_failed_email
from utils.error_logging import log_error

router = APIRouter(tags=["webhooks"])

_BUNNY_LIBRARY_ID = os.getenv("BUNNY_LIBRARY_ID")

# Bunny encoding status codes
_STATUS_FINISHED = 3
_STATUS_RESOLUTION_FINISHED = 4  # first resolution done = video is now playable
_STATUS_FAILED = 5


def _verify_signature(raw_body: bytes, signature: str, version: str, algorithm: str) -> bool:
    """Validate Bunny Stream webhook signature (v1 / hmac-sha256).

    Signing secret is the library's Read-Only API key (BUNNY_READ_ONLY_API_KEY).
    Uses constant-time comparison to prevent timing attacks.
    """
    read_only_key = os.getenv("BUNNY_READ_ONLY_API_KEY", "")
    if not read_only_key:
        print("[Webhook] BUNNY_READ_ONLY_API_KEY is not set — cannot verify signature")
        return False
    if version != "v1" or algorithm != "hmac-sha256":
        return False
    expected = hmac.new(
        read_only_key.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/webhooks/bunny")
async def bunny_video_encoded(request: Request):
    """
    Receives Bunny.net Stream encoding webhooks.
    Configure in Bunny dashboard: Stream → select library → Settings → Webhook URL
    Set URL to: https://your-api.railway.app/webhooks/bunny
    Signing secret = the library's Read-Only API key (BUNNY_READ_ONLY_API_KEY env var).
    """
    # Read raw body before any parsing — required for valid HMAC verification
    raw_body = await request.body()

    sig_version = request.headers.get("X-BunnyStream-Signature-Version", "")
    sig_algorithm = request.headers.get("X-BunnyStream-Signature-Algorithm", "")
    sig_header = request.headers.get("X-BunnyStream-Signature", "")

    read_only_key = os.getenv("BUNNY_READ_ONLY_API_KEY", "")
    if read_only_key and not _verify_signature(raw_body, sig_header, sig_version, sig_algorithm):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    body = json.loads(raw_body)
    library_id = body.get("VideoLibraryId")
    video_guid = body.get("VideoGuid")
    status_code = body.get("Status")

    if str(library_id) != str(_BUNNY_LIBRARY_ID):
        raise HTTPException(status_code=400, detail="Library ID mismatch")

    # Status 4 (Resolution Finished) = first playable moment — don't wait for full encode
    # Status 3 (Finished) = full encode done, also mark ready if somehow missed status 4
    if status_code in (_STATUS_FINISHED, _STATUS_RESOLUTION_FINISHED):
        processing_status = "ready"
    elif status_code == _STATUS_FAILED:
        processing_status = "failed"
    else:
        return {"ok": True}

    # Only notify on the first transition out of 'processing' (status 4 fires once per resolution)
    bunny_video = db.bunny_videos.get_by_bunny_id(video_guid)
    was_processing = bunny_video and getattr(bunny_video, "processing_status", "processing") == "processing"

    db.bunny_videos.update_by_bunny_id(video_guid, processing_status=processing_status)

    if was_processing:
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
        log_error(
            error_type="webhook_notification_error",
            error_message=str(e),
            endpoint="/webhooks/bunny",
            exc=e,
            properties={"video_guid": video_guid, "processing_status": processing_status},
        )
