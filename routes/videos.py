import traceback

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.dependencies import db, bunny
from app.schemas import VideoUploadResponse
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["videos"])


@router.post("/videos/create-upload", response_model=VideoUploadResponse)
def create_video_upload(title: str, user_id: str = Depends(get_current_user)):
    """Create a Bunny video, save to DB, and return TUS upload credentials."""
    try:
        video = bunny.create_video(title)
        video_id = video["guid"]
        db.bunny_videos.create(bunny_id=video_id, episode_id=None)
        headers = bunny.tus_presign_headers(video_id)
        return VideoUploadResponse(
            videoId=video_id,
            libraryId=headers["LibraryId"],
            signature=headers["AuthorizationSignature"],
            expirationTime=headers["AuthorizationExpire"],
        )
    except Exception as e:
        print(f"ERROR in create_video_upload: {e}")
        print(traceback.format_exc())
        return JSONResponse({"error": str(e)}, status_code=500)
