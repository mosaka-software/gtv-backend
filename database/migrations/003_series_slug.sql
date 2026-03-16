-- GTV Platform: Series slug support for shareable URLs
-- March 2026

-- Add slug column to series table
ALTER TABLE series ADD COLUMN IF NOT EXISTS slug text;

-- Unique index on slug (partial — only non-null values)
CREATE UNIQUE INDEX IF NOT EXISTS idx_series_slug_unique
  ON series (slug)
  WHERE slug IS NOT NULL;

-- Backfill existing series: slugify title + append id for uniqueness
UPDATE series
SET slug = CONCAT(
  REGEXP_REPLACE(
    REGEXP_REPLACE(
      LOWER(title),
      '[^a-z0-9]+', '-', 'g'
    ),
    '^-+|-+$', '', 'g'
  ),
  '-', id
)
WHERE slug IS NULL;
