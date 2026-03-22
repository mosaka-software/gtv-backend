-- GTV Platform: Supabase Storage policies for covers bucket
-- March 2026
--
-- Prerequisites:
--   1. Create a PUBLIC bucket named "covers" in Supabase Dashboard > Storage
--   2. Set allowed MIME types: image/jpeg, image/png, image/webp, image/gif
--   3. Set max file size: 5 MB (5242880 bytes)
--   4. Run this migration to add RLS policies

-- Anyone can view cover images (public bucket)
CREATE POLICY "Public read access on covers"
ON storage.objects FOR SELECT
USING (bucket_id = 'covers');

-- Only series owners can upload covers
CREATE POLICY "Series owners can upload covers"
ON storage.objects FOR INSERT
WITH CHECK (
  bucket_id = 'covers'
  AND auth.uid() IN (
    SELECT owner_id FROM public.series
    WHERE id = (storage.foldername(name))[1]::bigint
  )
);

-- Only series owners can overwrite covers (upsert)
CREATE POLICY "Series owners can update covers"
ON storage.objects FOR UPDATE
USING (
  bucket_id = 'covers'
  AND auth.uid() IN (
    SELECT owner_id FROM public.series
    WHERE id = (storage.foldername(name))[1]::bigint
  )
);

-- Only series owners can delete covers
CREATE POLICY "Series owners can delete covers"
ON storage.objects FOR DELETE
USING (
  bucket_id = 'covers'
  AND auth.uid() IN (
    SELECT owner_id FROM public.series
    WHERE id = (storage.foldername(name))[1]::bigint
  )
);
