-- Migration 007: Expanded creator profiles for public pages
--
-- Adds rich profile fields to the existing profiles table:
--   bio            - short creator bio / about text
--   avatar_url     - profile picture (media_assets bucket)
--   social_links   - JSONB map of platform -> url
--                    e.g. {"instagram":"...","imdb":"...","vimeo":"..."}
--   profile_sections - JSONB ordered array of section configs
--                    drives the public profile page layout;
--                    designed for future drag-and-drop curation.
--                    e.g. [{"type":"bio","visible":true},{"type":"work","visible":true},{"type":"links","visible":true}]
--
-- The profiles.username column already exists (from 001_full_schema.sql).
-- A username is required to have a public-facing /@username page.

ALTER TABLE profiles
    ADD COLUMN IF NOT EXISTS bio              text,
    ADD COLUMN IF NOT EXISTS avatar_url       text,
    ADD COLUMN IF NOT EXISTS social_links     jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS profile_sections jsonb NOT NULL DEFAULT '[{"type":"bio","visible":true},{"type":"links","visible":true},{"type":"work","visible":true}]';

-- Index for fast public profile lookup by username
CREATE UNIQUE INDEX IF NOT EXISTS idx_profiles_username ON profiles (username)
    WHERE username IS NOT NULL;
