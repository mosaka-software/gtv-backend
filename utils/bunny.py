import os
import requests
import time
import hashlib
from typing import Dict


class Bunny:
    def __init__(self):
        self.api_key = os.environ.get("BUNNY_API_KEY")
        self.library_id = os.environ.get("BUNNY_LIBRARY_ID")
        self.pull_zone = os.environ.get("BUNNY_PULL_ZONE")
        self.token_auth_key = os.environ.get("BUNNY_TOKEN_AUTH_KEY")

    def create_video(self, title: str) -> dict:
        """
        Create a new video on Bunny.net Stream.

        Args:
            title: The title of the video

        Returns:
            dict: The API response containing video details (including guid for upload)
        """
        if not self.library_id:
            raise ValueError("BUNNY_LIBRARY_ID must be set, currently set to: ", self.library_id)

        if not self.api_key:
            raise ValueError("BUNNY_API_KEY must be set, currently set to: ", self.api_key)

        url = f"https://video.bunnycdn.com/library/{self.library_id}/videos"
        headers = {
            "AccessKey": self.api_key,
            "accept": "application/json",
            "content-type": "application/json",
        }
        data = {"title": title}
        response = requests.post(url, headers=headers, json=data)
        response.raise_for_status()
        return response.json()

    def tus_presign_headers(self, video_id: str, ttl_seconds: int = 3600) -> Dict[str, str]:
        expires = int(time.time()) + ttl_seconds  # unix seconds
        sig_str = f"{self.library_id}{self.api_key}{expires}{video_id}"
        signature = hashlib.sha256(sig_str.encode("utf-8")).hexdigest()

        return {
            "AuthorizationSignature": signature,
            "AuthorizationExpire": str(expires),
            "LibraryId": str(self.library_id),
            "VideoId": video_id,
        }

    def get_video_status(self, video_id: str) -> int | None:
        """Fetch the current processing status code from Bunny's API.

        Returns the numeric status code, or None on error.
        Bunny status codes: 0=Created, 1=Uploaded, 2=Processing, 3=Transcoding,
        4=Finished, 5=ResolutionProcessing, 6=Failed.
        """
        if not self.library_id or not self.api_key:
            return None
        try:
            url = f"https://video.bunnycdn.com/library/{self.library_id}/videos/{video_id}"
            response = requests.get(url, headers={"AccessKey": self.api_key, "accept": "application/json"})
            response.raise_for_status()
            return response.json().get("status")
        except Exception:
            return None

    def signed_stream_url(self, video_guid: str, ttl_seconds: int = 3600) -> str:
        """Generate a signed streaming URL for a video.

        Uses path-based token format so hls.js sub-playlist requests inherit the token.
        Falls back to a plain (unsigned) URL if BUNNY_TOKEN_AUTH_KEY is not configured.
        """
        import base64
        from urllib.parse import quote

        plain_url = f"https://{self.pull_zone}.b-cdn.net/{video_guid}/playlist.m3u8"

        if not self.token_auth_key:
            print(f"[Bunny] BUNNY_TOKEN_AUTH_KEY not set — serving unsigned URL for {video_guid}")
            return plain_url

        directory_path = f"/{video_guid}/"
        expires = int(time.time()) + ttl_seconds

        # Bunny path-based token: SHA256(token_auth_key + directory_path + expires)
        hashable = f"{self.token_auth_key}{directory_path}{expires}"
        token_bytes = hashlib.sha256(hashable.encode()).digest()
        token = base64.b64encode(token_bytes).decode()
        token = token.replace("+", "-").replace("/", "_").replace("=", "")

        token_path_encoded = quote(directory_path, safe="")
        return f"https://{self.pull_zone}.b-cdn.net/bcdn_token={token}&expires={expires}&token_path={token_path_encoded}{directory_path}playlist.m3u8"
