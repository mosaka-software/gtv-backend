-- Add processing status tracking and uploader identity to bunny_videos.
-- processing_status transitions: 'processing' → 'ready' | 'failed'
-- uploader_user_id is stored at video creation so we can email the right person on webhook.

ALTER TABLE bunny_videos
    ADD COLUMN IF NOT EXISTS processing_status text NOT NULL DEFAULT 'processing',
    ADD COLUMN IF NOT EXISTS uploader_user_id  text;
