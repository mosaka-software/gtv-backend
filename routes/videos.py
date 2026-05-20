import traceback

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.dependencies import db, bunny
from app.schemas import VideoUploadResponse
from utils.jwt_auth import get_current_user
from utils.error_logging import log_error

router = APIRouter(tags=["videos"])


@router.post("/videos/create-upload", response_model=VideoUploadResponse)
def create_video_upload(title: str, user_id: str = Depends(get_current_user)):
    """Create a Bunny video, save to DB, and return TUS upload credentials."""
    try:
        video = bunny.create_video(title)
        video_id = video["guid"]
        db.bunny_videos.create(bunny_id=video_id, episode_id=None, uploader_user_id=user_id)
        headers = bunny.tus_presign_headers(video_id)
        return VideoUploadResponse(
            videoId=video_id,
            libraryId=headers["LibraryId"],
            signature=headers["AuthorizationSignature"],
            expirationTime=headers["AuthorizationExpire"],
        )
    except Exception as e:
        log_error(
            error_type="video_upload_error",
            error_message=str(e),
            endpoint="/videos/create-upload",
            user_id=user_id,
            exc=e,
        )
        return JSONResponse({"error": str(e)}, status_code=500)


_BUNNY_READY_CODES = {3, 4}   # Transcoding done / first resolution done
_BUNNY_FAILED_CODES = {5, 6}  # ResolutionProcessing failed / Error


@router.get("/videos/status/{episode_id}")
def get_video_status(episode_id: int):
    """Lightweight polling endpoint for video processing status.

    Falls back to checking Bunny's API directly when the DB status is still
    'processing' — this self-heals if the webhook was never received.
    """
    bunny_video = db.bunny_videos.get_by_episode(episode_id)
    if not bunny_video:
        raise HTTPException(status_code=404, detail="Video not found")

    db_status = bunny_video.processing_status
    if db_status != "processing":
        return {"episode_id": episode_id, "status": db_status}

    # DB still shows 'processing' — check Bunny's API directly as a fallback
    bunny_code = bunny.get_video_status(bunny_video.bunny_id)
    if bunny_code is not None:
        if bunny_code in _BUNNY_READY_CODES:
            db.bunny_videos.update_by_bunny_id(bunny_video.bunny_id, processing_status="ready")
            return {"episode_id": episode_id, "status": "ready"}
        if bunny_code in _BUNNY_FAILED_CODES:
            db.bunny_videos.update_by_bunny_id(bunny_video.bunny_id, processing_status="failed")
            return {"episode_id": episode_id, "status": "failed"}

    return {"episode_id": episode_id, "status": "processing"}
