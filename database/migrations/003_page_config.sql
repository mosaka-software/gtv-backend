-- Add page_config JSONB column for widget layout configuration.
-- Stores widget types, positions, and sizes for the series page grid.
ALTER TABLE series_display
  ADD COLUMN IF NOT EXISTS page_config jsonb;
