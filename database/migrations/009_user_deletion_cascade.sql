-- Migration 009: ON DELETE rules so an auth.users delete cleans up after itself.
-- Run this once in the Supabase SQL editor.
--
-- Why: every foreign key in 001/004/005 was created with no ON DELETE clause, so
-- they all defaulted to NO ACTION. That means deleting a user from auth.users is
-- blocked by any referencing row, which is why removing a user required manual,
-- hand-written cleanup each time. This migration sets explicit referential
-- actions across the whole user -> ... -> child graph so that deleting a user
-- cascades deterministically.
--
-- Policy (decided with the team):
--   CASCADE   — content & access the user owns (gone with the user)
--   SET NULL  — analytics rows (keep the row, drop the user link)
--   RESTRICT  — transactions (financial history; a user with ANY transaction
--               cannot be deleted — the app blocks and reports it instead)
--
-- For CASCADE on `series` to actually propagate, every table that references
-- series/episodes/events must also have a referential action — they're all
-- set below.
--
-- Safe to re-run: each FK is dropped (by whatever name it currently has) and
-- re-created with the desired rule.


-- Helper: find the existing single-column FK on (table, column) — whatever its
-- name — drop it, and re-add it with the given ON DELETE action. p_not_valid
-- adds the constraint NOT VALID (skips scanning existing rows) for brand-new FKs
-- on columns that may already hold orphaned values; the ON DELETE action still
-- fires for future deletes.
CREATE OR REPLACE FUNCTION _set_fk_ondelete(
    p_table     text,
    p_column    text,
    p_ref       text,   -- e.g. 'auth.users' or 'public.series'
    p_ref_col   text,
    p_action    text,   -- 'CASCADE' | 'SET NULL' | 'RESTRICT' | 'NO ACTION'
    p_not_valid boolean DEFAULT false
) RETURNS void AS $$
DECLARE
    v_conname text;
    v_newname text := p_table || '_' || p_column || '_fkey';
BEGIN
    SELECT con.conname
      INTO v_conname
      FROM pg_constraint con
      JOIN pg_class      rel ON rel.oid = con.conrelid
      JOIN pg_namespace  ns  ON ns.oid  = rel.relnamespace
     WHERE con.contype = 'f'
       AND ns.nspname  = 'public'
       AND rel.relname = p_table
       AND con.conkey  = ARRAY[
             (SELECT att.attnum FROM pg_attribute att
               WHERE att.attrelid = rel.oid AND att.attname = p_column)
           ]
     LIMIT 1;

    IF v_conname IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.%I DROP CONSTRAINT %I', p_table, v_conname);
    END IF;

    EXECUTE format(
        'ALTER TABLE public.%I ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES %s(%I) ON DELETE %s %s',
        p_table, v_newname, p_column, p_ref, p_ref_col, p_action,
        CASE WHEN p_not_valid THEN 'NOT VALID' ELSE '' END
    );
END;
$$ LANGUAGE plpgsql;


-- ── Direct references to auth.users ─────────────────────────────────────────
-- Content & access the user owns -> CASCADE.
SELECT _set_fk_ondelete('profiles',             'user_id', 'auth.users', 'id', 'CASCADE');
SELECT _set_fk_ondelete('series',               'owner_id','auth.users', 'id', 'CASCADE');
SELECT _set_fk_ondelete('user_access',          'user_id', 'auth.users', 'id', 'CASCADE');
SELECT _set_fk_ondelete('user_stripe_accounts', 'user_id', 'auth.users', 'id', 'CASCADE');

-- Analytics -> keep the row, null the user link.
SELECT _set_fk_ondelete('analytics_events', 'user_id', 'auth.users', 'id', 'SET NULL');
SELECT _set_fk_ondelete('analytics_errors', 'user_id', 'auth.users', 'id', 'SET NULL');

-- Transactions -> RESTRICT. Financial history is never silently deleted; a user
-- with any transaction (as buyer or seller) is blocked from deletion by the app,
-- and this DB rule is the backstop if the app check is ever bypassed.
SELECT _set_fk_ondelete('transactions', 'customer_id', 'auth.users', 'id', 'RESTRICT');
SELECT _set_fk_ondelete('transactions', 'creator_id',  'auth.users', 'id', 'RESTRICT');

-- ── series subtree (so series CASCADE propagates) ───────────────────────────
SELECT _set_fk_ondelete('episodes',       'series_id', 'public.series', 'id', 'CASCADE');
SELECT _set_fk_ondelete('series_display', 'series_id', 'public.series', 'id', 'CASCADE');
SELECT _set_fk_ondelete('user_access',    'series_id', 'public.series', 'id', 'CASCADE');
SELECT _set_fk_ondelete('events',         'series_id', 'public.series', 'id', 'CASCADE');
-- A series with transactions can't be deleted (consistent with the RESTRICT
-- above — such a series belongs to a creator who is themselves un-deletable).
SELECT _set_fk_ondelete('transactions',   'series_id', 'public.series', 'id', 'RESTRICT');

-- ── episodes subtree ────────────────────────────────────────────────────────
SELECT _set_fk_ondelete('bunny_videos', 'episode_id', 'public.episodes', 'id', 'CASCADE');

-- ── events subtree ──────────────────────────────────────────────────────────
SELECT _set_fk_ondelete('event_registrations', 'event_id',       'public.events',       'id', 'CASCADE');
SELECT _set_fk_ondelete('event_registrations', 'transaction_id', 'public.transactions', 'id', 'SET NULL');

-- ── loose uuid columns that hold a user id but never had an FK ───────────────
-- events.creator_id and event_registrations.user_id were declared as plain uuid
-- (no REFERENCES), so they would dangle after a delete. Add real FKs now, with
-- CASCADE, NOT VALID so any pre-existing orphans (e.g. users deleted before this
-- migration) don't block the ALTER.
SELECT _set_fk_ondelete('events',              'creator_id', 'auth.users', 'id', 'CASCADE', true);
SELECT _set_fk_ondelete('event_registrations', 'user_id',    'auth.users', 'id', 'CASCADE', true);


DROP FUNCTION _set_fk_ondelete(text, text, text, text, text, boolean);


-- Verify: list the ON DELETE rule now in force for every FK that references
-- auth.users (confdeltype: c=cascade, n=set null, r=restrict, a=no action).
SELECT
    (child_ns.nspname || '.' || child.relname) AS child_table,
    att.attname                                AS child_column,
    CASE con.confdeltype
        WHEN 'c' THEN 'CASCADE'  WHEN 'n' THEN 'SET NULL'
        WHEN 'r' THEN 'RESTRICT' WHEN 'a' THEN 'NO ACTION'
        WHEN 'd' THEN 'SET DEFAULT' ELSE con.confdeltype::text
    END                                        AS on_delete,
    con.convalidated                           AS validated
FROM pg_constraint con
JOIN pg_class     child     ON child.oid     = con.conrelid
JOIN pg_namespace child_ns  ON child_ns.oid  = child.relnamespace
JOIN pg_class     parent    ON parent.oid    = con.confrelid
JOIN pg_namespace parent_ns ON parent_ns.oid = parent.relnamespace
JOIN unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord) ON true
JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = k.attnum
WHERE con.contype = 'f'
  AND parent_ns.nspname = 'auth'
  AND parent.relname    = 'users'
ORDER BY on_delete, child_table;
