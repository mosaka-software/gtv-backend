-- GTV Platform: Fundraise Release, Seasons, Hidden Episodes
-- March 2026
--
-- Adds fundraise and unreleased release types, seasons (replacing collections),
-- and hidden episodes.

-- ============================================================
-- series: add seasons list and fundraise baseline
-- ============================================================
ALTER TABLE series ADD COLUMN IF NOT EXISTS seasons text;
-- JSON array of season names in order, e.g. '["Season 1","Season 2"]'

ALTER TABLE series ADD COLUMN IF NOT EXISTS fundraise_baseline bigint;
-- Snapshot of series gross transaction total (cents) when fundraise chain began.
-- NULL when no fundraise episodes exist or none are active yet.

-- ============================================================
-- episodes: add season and hidden
-- ============================================================
ALTER TABLE episodes ADD COLUMN IF NOT EXISTS season text;
-- Season name, must match a value in the parent series.seasons array.

ALTER TABLE episodes ADD COLUMN IF NOT EXISTS hidden boolean NOT NULL DEFAULT false;
-- Hidden episodes are invisible to viewers and excluded from sequential ordering.
-- Any release type can be hidden. Hiding/unhiding preserves rank position.

-- ============================================================
-- function: sum gross transaction amounts for a series
-- ============================================================
CREATE OR REPLACE FUNCTION get_series_total(p_series_id bigint)
RETURNS bigint AS $$
    SELECT COALESCE(SUM(price), 0) FROM transactions WHERE series_id = p_series_id;
$$ LANGUAGE sql;

-- ============================================================
-- drop collections table (replaced by seasons)
-- ============================================================
-- DROP TABLE IF EXISTS collections;
