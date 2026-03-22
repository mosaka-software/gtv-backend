-- GTV Platform: Series display/presentation data
-- March 2026

CREATE TABLE IF NOT EXISTS series_display (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  series_id bigint NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  cover_url text,
  UNIQUE(series_id)
);
