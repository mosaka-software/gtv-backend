-- Migration 012: Enable Row Level Security on the funding tables.
-- The backend accesses these via the Supabase SERVICE ROLE key, which BYPASSES RLS,
-- so enabling RLS with NO policies locks out anon/authenticated (public) PostgREST
-- access while the backend keeps full access. Critical for funding_profiles, which
-- holds PII + consent-gated demographics (protected attributes; privacy promise).
-- The frontend reaches funding data through the FastAPI backend, never via the anon key,
-- so this breaks nothing. Idempotent (ENABLE RLS is a no-op if already on).
-- RUN ON STAGING AND PROD.

ALTER TABLE funding_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE funding_opportunities ENABLE ROW LEVEL SECURITY;
