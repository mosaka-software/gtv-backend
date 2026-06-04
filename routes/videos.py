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


@router.post("/videos/refresh-credentials/{bunny_id}", response_model=VideoUploadResponse)
def refresh_video_credentials(bunny_id: str, user_id: str = Depends(get_current_user)):
    """Re-sign TUS upload headers for an EXISTING bunny video.

    Bunny TUS signatures are `sha256(library_id + api_key + expires + video_id)` —
    they're scoped to a specific video. A long upload on a slow connection can
    outlast the original signature's TTL; the client resumes by calling this to
    get fresh headers for the SAME bunny_id (no new Bunny video is created).
    """
    try:
        bunny_video = db.bunny_videos.get_by_bunny_id(bunny_id)
        if not bunny_video:
            raise HTTPException(status_code=404, detail="Video not found")
        if bunny_video.uploader_user_id != user_id:
            raise HTTPException(status_code=403, detail="Not the uploader of this video")
        headers = bunny.tus_presign_headers(bunny_id)
        return VideoUploadResponse(
            videoId=bunny_id,
            libraryId=headers["LibraryId"],
            signature=headers["AuthorizationSignature"],
            expirationTime=headers["AuthorizationExpire"],
        )
    except HTTPException:
        raise
    except Exception as e:
        log_error(
            error_type="video_refresh_error",
            error_message=str(e),
            endpoint="/videos/refresh-credentials",
            user_id=user_id,
            exc=e,
        )
        return JSONResponse({"error": str(e)}, status_code=500)


# FIXME(frontend-flag 2026-06): Premature "ready" causes a broken player.
# The web UI flips its Play button on as soon as this endpoint returns "ready",
# but users report the stream 404s/stalls for a few minutes after Play appears,
# then works on a later refresh. Root cause is here: code 3 is "Transcoding"
# (still in progress — see utils/bunny.py:58-59), NOT done, yet it's in the
# READY set. Bunny finishes transcoding (and only later makes the HLS playlist
# fully servable) around code 4 = "Finished". Treating 3 as ready surfaces a
# playable-looking UI before the manifest exists.
#   Recommended fix: mark ready only on code 4 (and ideally confirm the playlist
#   is reachable / encodeProgress == 100 before flipping). Also reconcile the
#   FAILED set: utils/bunny.py documents 5 = "ResolutionProcessing" (a non-fatal
#   in-progress state), so {5, 6} may be mislabeling an in-progress video as
#   failed. Verify the real Bunny status enum for this library before changing.
_BUNNY_READY_CODES = {3, 4}   # Transcoding done / first resolution done
_BUNNY_FAILED_CODES = {5, 6}  # ResolutionProcessing failed / Error


def _resolve_processing_status(bunny_video) -> str:
    """Return current processing status, falling back to a live Bunny API check
    if the DB still says 'processing' (self-heals when the webhook never fires)."""
    db_status = bunny_video.processing_status
    if db_status != "processing":
        return db_status

    bunny_code = bunny.get_video_status(bunny_video.bunny_id)
    if bunny_code is None:
        return "processing"
    if bunny_code in _BUNNY_READY_CODES:
        db.bunny_videos.update_by_bunny_id(bunny_video.bunny_id, processing_status="ready")
        return "ready"
    if bunny_code in _BUNNY_FAILED_CODES:
        db.bunny_videos.update_by_bunny_id(bunny_video.bunny_id, processing_status="failed")
        return "failed"
    return "processing"


@router.get("/videos/status/{episode_id}")
def get_video_status(episode_id: int):
    """Lightweight polling endpoint for video processing status."""
    bunny_video = db.bunny_videos.get_by_episode(episode_id)
    if not bunny_video:
        raise HTTPException(status_code=404, detail="Video not found")
    return {"episode_id": episode_id, "status": _resolve_processing_status(bunny_video)}


@router.get("/videos/status/by-bunny-id/{bunny_id}")
def get_video_status_by_bunny_id(
    bunny_id: str,
    user_id: str = Depends(get_current_user),
):
    """Same as /videos/status/{episode_id} but keyed by bunny_id.

    Used by the mobile upload flow, which has the bunny_id from create-upload
    immediately but doesn't have an episode_id until the user taps Publish.
    Lets the creator UI surface a real 'processing' state between TUS finishing
    bytes and Bunny finishing encoding.

    Authenticated: bunny_ids are opaque GUIDs so enumeration isn't a real
    concern, but requiring auth keeps this route consistent with the rest of
    /videos/*. The caller is already authenticated when polling.
    """
    bunny_video = db.bunny_videos.get_by_bunny_id(bunny_id)
    if not bunny_video:
        raise HTTPException(status_code=404, detail="Video not found")
    return {"bunny_id": bunny_id, "status": _resolve_processing_status(bunny_video)}
