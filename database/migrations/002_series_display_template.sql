-- Add template column to series_display for widget layout templates.
ALTER TABLE series_display
  ADD COLUMN IF NOT EXISTS template text;
