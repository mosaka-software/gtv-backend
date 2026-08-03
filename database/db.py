"""Supabase database layer.

Repository classes provide CRUD and domain-specific query methods for each table.
SupabaseDatabase wires them together with a single Supabase client.

Table schemas are documented in database/migrations/001_initial_schema.sql.
"""

import json
import logging
import os
from datetime import datetime, timezone
from types import SimpleNamespace

from supabase import create_client

from utils.release import RELEASE_MAP

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _row(data: dict) -> SimpleNamespace:
    """Convert a dict to a SimpleNamespace so attributes are accessible via dot notation."""
    return SimpleNamespace(**data)


def _rows(data: list[dict]) -> list:
    return [_row(d) for d in data]


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------


class BaseRepository:
    """Base repository with common CRUD operations."""

    def __init__(self, client, table_name: str):
        self.client = client
        self.table_name = table_name

    @property
    def _table(self):
        return self.client.table(self.table_name)

    def create(self, **fields):
        result = self._table.insert(fields).execute()
        return _row(result.data[0])

    def get(self, id):
        result = self._table.select("*").eq("id", id).execute()
        if not result.data:
            raise IndexError(f"No {self.table_name} with id={id}")
        return _row(result.data[0])

    def list_all(self):
        result = self._table.select("*").execute()
        return _rows(result.data)

    def update(self, id, **fields):
        result = self._table.update(fields).eq("id", id).execute()
        if result.data:
            return _row(result.data[0])
        return None

    def delete(self, id):
        self._table.delete().eq("id", id).execute()


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


class ProfilesRepository:
    """Repository for the profiles table. Primary key is user_id (from Supabase Auth)."""

    def __init__(self, client):
        self.client = client
        self.table_name = "profiles"

    @property
    def _table(self):
        return self.client.table(self.table_name)

    def create(self, user_id):
        result = self._table.insert({"user_id": user_id}).execute()
        return _row(result.data[0])

    def get(self, user_id):
        result = self._table.select("*").eq("user_id", user_id).execute()
        return _row(result.data[0]) if result.data else None

    def get_by_username(self, username):
        result = self._table.select("*").eq("username", username).execute()
        return _row(result.data[0]) if result.data else None

    def update(self, user_id, **fields):
        result = self._table.update(fields).eq("user_id", user_id).execute()
        if result.data:
            return _row(result.data[0])
        return None

    def list_all(self):
        result = self._table.select("*").execute()
        return _rows(result.data)

    def delete(self, user_id):
        self._table.delete().eq("user_id", user_id).execute()


# ---------------------------------------------------------------------------
# Series
# ---------------------------------------------------------------------------


class SeriesRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "series")

    def get_by_slug(self, slug: str):
        result = self._table.select("*").eq("slug", slug).execute()
        if not result.data:
            raise IndexError(f"No series with slug={slug}")
        return _row(result.data[0])

    def list_all(self):
        result = self._table.select("*").eq("status", "active").execute()
        return _rows(result.data)

    def list_by_owner(self, owner_id):
        result = (
            self._table.select("*")
            .eq("owner_id", owner_id)
            .neq("status", "deleted")
            .neq("status", "removed")
            .execute()
        )
        return _rows(result.data)


# ---------------------------------------------------------------------------
# Episodes
# ---------------------------------------------------------------------------


class EpisodeRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "episodes")

    def _get_release_kwargs(self, episode) -> dict:
        return json.loads(episode.release_kwargs) if episode.release_kwargs else {}

    def _check_release_condition(self, release_type: str, release_kwargs: dict, **context) -> bool:
        if release_type not in RELEASE_MAP:
            raise ValueError(f"Unknown release type: {release_type}")
        release = RELEASE_MAP[release_type](**release_kwargs)
        return release.release_condition_met(**context)

    def _mark_released(self, episode) -> None:
        ts = int(datetime.now(timezone.utc).timestamp())
        self._table.update({"released": True, "released_ts": ts}).eq(
            "id", episode.id
        ).execute()
        episode.released = True
        episode.released_ts = ts

    def _sort_by_season_and_rank(self, episodes, seasons_order):
        """Sort episodes by season order then rank within each season."""
        season_index = {name: i for i, name in enumerate(seasons_order)}
        default_index = len(seasons_order)
        episodes.sort(key=lambda ep: (season_index.get(ep.season, default_index), ep.rank or 0))

    def _check_releases(self, episodes, fundraise_baseline, series_total):
        """Single-pass release check and active fundraise identification.

        Non-fundraise episodes release independently based on their own conditions.
        Fundraise episodes release in chain order — each must release before the
        next can be evaluated. The first unreleased fundraise that doesn't meet
        its threshold becomes the active fundraise and gets computed fields attached.

        Returns fundraise_baseline (caller persists if changed).
        """
        fundraise_blocked = False
        cumulative = fundraise_baseline

        for ep in episodes:
            if ep.hidden or getattr(ep, "status", "active") != "active":
                continue

            release_type = ep.release_type or "immediate"
            kwargs = self._get_release_kwargs(ep)

            if release_type == "fundraise":
                amount = kwargs.get("fundraise_amount", 0)

                if ep.released:
                    if cumulative is not None:
                        cumulative += amount
                    continue

                # Capture baseline on the first unreleased fundraise
                if cumulative is None:
                    cumulative = series_total
                    fundraise_baseline = series_total

                if fundraise_blocked:
                    continue

                threshold = cumulative + amount
                context = {"series_total": series_total, "threshold": threshold}
                if self._check_release_condition(release_type, kwargs, **context):
                    self._mark_released(ep)
                    cumulative = threshold
                else:
                    fundraise_blocked = True
                    ep.fundraise_start = cumulative
                    ep.fundraise_end = threshold
                    raised = max(0, min(amount, series_total - cumulative))
                    ep.fundraise_raised = raised
                    if amount > 0:
                        ep.fundraise_progress = max(0.0, min(1.0, raised / amount))
                    else:
                        ep.fundraise_progress = 1.0
            else:
                if not ep.released:
                    if self._check_release_condition(release_type, kwargs):
                        self._mark_released(ep)

        # Clear baseline if no unreleased fundraise episodes remain
        has_unreleased_fundraise = any(
            ep.release_type == "fundraise" and not ep.released
            for ep in episodes
        )
        if not has_unreleased_fundraise:
            fundraise_baseline = None

        return fundraise_baseline

    def create_with_release(self, release_type: str, release_kwargs: dict, **fields):
        released = self._check_release_condition(release_type, release_kwargs)
        released_ts = None
        if released:
            released_ts = int(datetime.now(timezone.utc).timestamp())
        fields.update(
            {
                "release_type": release_type,
                "release_kwargs": json.dumps(release_kwargs),
                "released": released,
                "released_ts": released_ts,
            }
        )
        result = self._table.insert(fields).execute()
        return _row(result.data[0])

    def list_by_series(
        self,
        series_id,
        seasons_order=None,
        fundraise_baseline=None,
        series_total=0,
        check_release=True,
        include_hidden=False,
    ):
        """Fetch episodes for a series with release checks and fundraise data.

        Returns (episodes, fundraise_baseline).
        The active fundraise episode will have fundraise_start, fundraise_end,
        and fundraise_progress set directly on it.
        The caller persists baseline if it changed.
        """
        result = (
            self._table.select("*")
            .eq("series_id", series_id)
            .order("rank")
            .execute()
        )
        episodes = _rows(result.data)

        if seasons_order:
            self._sort_by_season_and_rank(episodes, seasons_order)

        if check_release:
            fundraise_baseline = self._check_releases(
                episodes, fundraise_baseline, series_total
            )

        # Always exclude deleted episodes
        episodes = [ep for ep in episodes if getattr(ep, "status", "active") != "deleted"]

        if not include_hidden:
            episodes = [ep for ep in episodes if not ep.hidden]

        return episodes, fundraise_baseline


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


class EventsRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "events")

    def list_by_series(self, series_id, include_cancelled=False):
        query = (
            self._table.select("*")
            .eq("series_id", series_id)
            .neq("status", "deleted")
        )
        if not include_cancelled:
            query = query.neq("status", "cancelled")
        result = query.order("start_ts").execute()
        return _rows(result.data)

    def list_by_creator(self, creator_id):
        result = (
            self._table.select("*")
            .eq("creator_id", creator_id)
            .neq("status", "deleted")
            .order("start_ts")
            .execute()
        )
        return _rows(result.data)


# ---------------------------------------------------------------------------
# Event Registrations
# ---------------------------------------------------------------------------


class EventRegistrationsRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "event_registrations")

    def list_by_event(self, event_id):
        result = (
            self._table.select("*")
            .eq("event_id", event_id)
            .eq("status", "active")
            .execute()
        )
        return _rows(result.data)

    def list_by_user(self, user_id):
        result = (
            self._table.select("*")
            .eq("user_id", user_id)
            .eq("status", "active")
            .order("created_ts", desc=True)
            .execute()
        )
        return _rows(result.data)

    def get_by_event_and_user(self, event_id, user_id):
        result = (
            self._table.select("*")
            .eq("event_id", event_id)
            .eq("user_id", user_id)
            .execute()
        )
        return _row(result.data[0]) if result.data else None

    def count_by_event(self, event_id) -> int:
        result = (
            self._table.select("id", count="exact")
            .eq("event_id", event_id)
            .eq("status", "active")
            .execute()
        )
        return result.count or 0

    def create_registration(self, event_id, user_id, price_paid, currency, transaction_id=None):
        """Idempotent: returns the existing active registration if (event_id, user_id) is already registered."""
        existing = self.get_by_event_and_user(event_id, user_id)
        if existing and getattr(existing, "status", "active") == "active":
            return existing
        fields = {
            "event_id": event_id,
            "user_id": user_id,
            "price_paid": price_paid,
            "currency": currency,
        }
        if transaction_id is not None:
            fields["transaction_id"] = transaction_id
        return self.create(**fields)


# ---------------------------------------------------------------------------
# Bunny Videos
# ---------------------------------------------------------------------------


class BunnyVideoRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "bunny_videos")

    def get_by_episode(self, episode_id):
        result = self._table.select("*").eq("episode_id", episode_id).execute()
        return _row(result.data[0]) if result.data else None

    def get_by_bunny_id(self, bunny_id):
        result = self._table.select("*").eq("bunny_id", bunny_id).execute()
        return _row(result.data[0]) if result.data else None

    def update_by_bunny_id(self, bunny_id, **fields):
        """Update a bunny_videos row by bunny_id. Returns the updated row, or
        None if no match. The caller should treat None as a programming error
        (the bunny_videos row should always be created via /videos/create-upload
        before being referenced by an episode)."""
        video = self.get_by_bunny_id(bunny_id)
        if not video:
            logger.warning(
                "update_by_bunny_id: no bunny_videos row matches bunny_id=%s "
                "(fields=%s) — episode will be orphaned from its video",
                bunny_id,
                fields,
            )
            return None
        self._table.update(fields).eq("id", video.id).execute()
        return video

    def clear_episode(self, episode_id):
        video = self.get_by_episode(episode_id)
        if video:
            self._table.update({"episode_id": None}).eq("id", video.id).execute()


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------


class TransactionsRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "transactions")

    def get_by_stripe_id(self, stripe_transaction_id: str):
        result = (
            self._table.select("*")
            .eq("stripe_transaction_id", stripe_transaction_id)
            .execute()
        )
        return _row(result.data[0]) if result.data else None

    def get_series_total(self, series_id) -> int:
        """Sum of gross transaction amounts (price field) for a series via SQL."""
        result = self.client.rpc("get_series_total", {"p_series_id": series_id}).execute()
        return result.data or 0

    def list_by_customer(self, customer_id):
        result = (
            self._table.select("*")
            .eq("customer_id", customer_id)
            .order("created_ts", desc=True)
            .execute()
        )
        return _rows(result.data)

    def list_by_creator(self, creator_id):
        result = (
            self._table.select("*")
            .eq("creator_id", creator_id)
            .order("created_ts", desc=True)
            .execute()
        )
        return _rows(result.data)


# ---------------------------------------------------------------------------
# User Access
# ---------------------------------------------------------------------------


class UserAccessRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "user_access")

    def has_access(self, user_id, content_id, content_type) -> bool:
        result = (
            self._table.select("id")
            .eq("user_id", user_id)
            .eq("content_id", content_id)
            .eq("content_type", content_type)
            .execute()
        )
        return len(result.data) > 0

    def grant_access(self, user_id, series_id, content_id, content_type):
        if not self.has_access(user_id, content_id, content_type):
            return self.create(
                user_id=user_id,
                series_id=series_id,
                content_id=content_id,
                content_type=content_type,
            )
        return None

    def list_by_user(self, user_id):
        result = self._table.select("*").eq("user_id", user_id).execute()
        return _rows(result.data)

    def user_access_by_series(self, user_id, series_id):
        result = (
            self._table.select("*")
            .eq("user_id", user_id)
            .eq("series_id", series_id)
            .execute()
        )
        return _rows(result.data)

    def get_accessible_content_ids(self, user_id, series_id, content_type=None):
        query = self._table.select("content_id").eq("user_id", user_id).eq("series_id", series_id)
        if content_type:
            query = query.eq("content_type", content_type)
        result = query.execute()
        return [r["content_id"] for r in result.data]


# ---------------------------------------------------------------------------
# Series Display
# ---------------------------------------------------------------------------


class SeriesDisplayRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "series_display")

    def get_by_series(self, series_id):
        result = self._table.select("*").eq("series_id", series_id).execute()
        return _row(result.data[0]) if result.data else None

    def update(self, series_id, **fields):
        result = self._table.update(fields).eq("series_id", series_id).execute()
        if result.data:
            return _row(result.data[0])
        return None


# ---------------------------------------------------------------------------
# User Stripe Accounts
# ---------------------------------------------------------------------------


class UserStripeAccountRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "user_stripe_accounts")

    def get_by_user(self, user_id):
        result = self._table.select("*").eq("user_id", user_id).execute()
        return _row(result.data[0]) if result.data else None

    def get_by_stripe_id(self, stripe_account_id: str):
        result = (
            self._table.select("*")
            .eq("stripe_account_id", stripe_account_id)
            .execute()
        )
        return _row(result.data[0]) if result.data else None

    def update_status(self, stripe_account_id: str, onboarding_complete: bool, charges_enabled: bool):
        record = self.get_by_stripe_id(stripe_account_id)
        if record:
            self._table.update(
                {"onboarding_complete": onboarding_complete, "charges_enabled": charges_enabled}
            ).eq("id", record.id).execute()
            return True
        return False


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


class AnalyticsEventsRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "analytics_events")

    def log_event(self, event_type: str, user_id=None, session_id=None, properties=None):
        fields = {
            "event_type": event_type,
            "properties": properties or {},
        }
        if user_id:
            fields["user_id"] = user_id
        if session_id:
            fields["session_id"] = session_id
        result = self._table.insert(fields).execute()
        return _row(result.data[0])

    def count_unique_users(self, since_ts: int) -> int:
        """Count distinct authenticated users who had any event since since_ts."""
        result = (
            self._table.select("user_id")
            .gte("created_ts", since_ts)
            .not_.is_("user_id", "null")
            .execute()
        )
        user_ids = {row["user_id"] for row in result.data}
        return len(user_ids)

    def count_events(self, since_ts: int, event_type: str = None) -> int:
        """Count events since since_ts, optionally filtered by event_type."""
        query = self._table.select("id", count="exact").gte("created_ts", since_ts)
        if event_type:
            query = query.eq("event_type", event_type)
        result = query.execute()
        return result.count or 0

    def get_retention_pct(self, day_offset: int) -> float:
        """
        Bounded retention: % of users who had a user_signup event and then returned
        with any event exactly `day_offset` days (±12h window) after their signup.
        Returns a float 0-100 or None if no cohort data.
        """
        seconds_in_day = 86400
        window = seconds_in_day // 2  # ±12h

        # Get all signup events
        signups = (
            self._table.select("user_id, created_ts")
            .eq("event_type", "user_signup")
            .not_.is_("user_id", "null")
            .execute()
        )
        if not signups.data:
            return None

        cohort_size = len(signups.data)
        returned = 0

        for signup in signups.data:
            uid = signup["user_id"]
            ts = signup["created_ts"]
            target_start = ts + (day_offset * seconds_in_day) - window
            target_end = ts + (day_offset * seconds_in_day) + window
            check = (
                self._table.select("id", count="exact")
                .eq("user_id", uid)
                .gte("created_ts", target_start)
                .lte("created_ts", target_end)
                .not_.eq("event_type", "user_signup")
                .execute()
            )
            if check.count and check.count > 0:
                returned += 1

        return round((returned / cohort_size) * 100, 1) if cohort_size > 0 else None

    def get_monthly_retention_pct(self) -> float:
        """M1 retention: % of signup cohort from 2+ months ago who returned in month 2."""
        seconds_in_month = 30 * 86400

        signups = (
            self._table.select("user_id, created_ts")
            .eq("event_type", "user_signup")
            .not_.is_("user_id", "null")
            .execute()
        )
        if not signups.data:
            return None

        # Only consider users who signed up at least 30 days ago (so M1 window has closed)
        import time
        now = int(time.time())
        cutoff = now - seconds_in_month
        eligible = [s for s in signups.data if s["created_ts"] <= cutoff]
        if not eligible:
            return None

        returned = 0
        for signup in eligible:
            uid = signup["user_id"]
            ts = signup["created_ts"]
            window_start = ts + seconds_in_month
            window_end = ts + (2 * seconds_in_month)
            check = (
                self._table.select("id", count="exact")
                .eq("user_id", uid)
                .gte("created_ts", window_start)
                .lte("created_ts", window_end)
                .execute()
            )
            if check.count and check.count > 0:
                returned += 1

        return round((returned / len(eligible)) * 100, 1) if eligible else None

    def count_total_users(self) -> int:
        """Total distinct authenticated users ever seen."""
        result = (
            self._table.select("user_id")
            .not_.is_("user_id", "null")
            .execute()
        )
        return len({row["user_id"] for row in result.data})


class AnalyticsErrorsRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "analytics_errors")

    def log_error(self, error_type: str, error_message: str, stack_trace=None, endpoint=None, user_id=None, properties=None):
        fields = {
            "error_type": error_type,
            "error_message": error_message,
            "properties": properties or {},
        }
        if stack_trace:
            fields["stack_trace"] = stack_trace
        if endpoint:
            fields["endpoint"] = endpoint
        if user_id:
            fields["user_id"] = user_id
        result = self._table.insert(fields).execute()
        return _row(result.data[0])

    def count_errors(self, since_ts: int) -> int:
        result = (
            self._table.select("id", count="exact")
            .gte("created_ts", since_ts)
            .execute()
        )
        return result.count or 0

    def list_recent(self, limit: int = 20):
        result = (
            self._table.select("id, error_type, error_message, endpoint, user_id, created_ts")
            .order("created_ts", desc=True)
            .limit(limit)
            .execute()
        )
        return _rows(result.data)


# ---------------------------------------------------------------------------
# Database (aggregates all repositories)
# ---------------------------------------------------------------------------


class CreatorWhitelistRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "creator_whitelist")

    def is_whitelisted_by_user_id(self, user_id: str) -> bool:
        result = self._table.select("id").eq("user_id", user_id).execute()
        return len(result.data) > 0

    def is_whitelisted_by_email(self, email: str) -> bool:
        result = self._table.select("id").eq("email", email).execute()
        return len(result.data) > 0

    def set_user_id_for_email(self, email: str, user_id: str):
        self._table.update({"user_id": user_id}).eq("email", email).execute()

    def add(self, email: str, user_id: str | None = None):
        fields = {"email": email}
        if user_id:
            fields["user_id"] = user_id
        result = self._table.upsert(fields, on_conflict="email").execute()
        return _row(result.data[0])

    def remove_by_email(self, email: str):
        self._table.delete().eq("email", email).execute()

    def list_all(self):
        result = self._table.select("*").order("created_ts", desc=True).execute()
        return _rows(result.data)


class FilmmakerWaitlistRepository(BaseRepository):
    def __init__(self, client):
        super().__init__(client, "filmmaker_waitlist")

    def add(self, email: str, variant: str | None = None):
        payload = {"email": email}
        if variant is not None:
            payload["variant"] = variant
        result = self._table.upsert(payload, on_conflict="email").execute()
        return _row(result.data[0])

    def list_all(self):
        result = self._table.select("*").order("created_ts", desc=True).execute()
        return _rows(result.data)


class FundingProfilesRepository(BaseRepository):
    """funding_profiles — Sow Fund Radar intake. Keyed for upsert by email."""

    def __init__(self, client):
        super().__init__(client, "funding_profiles")

    def get_by_email(self, email: str):
        result = self._table.select("*").eq("email", email).execute()
        return _row(result.data[0]) if result.data else None

    def upsert_by_email(self, **fields):
        result = self._table.upsert(fields, on_conflict="email").execute()
        return _row(result.data[0])

    def list_all(self, since_ts: int | None = None):
        query = self._table.select("*")
        if since_ts:
            query = query.gte("created_ts", since_ts)
        result = query.order("created_ts", desc=True).execute()
        return _rows(result.data)

    def set_status(self, email: str, status: str):
        self._table.update({"status": status}).eq("email", email).execute()

    def set_confirmed(self, email: str):
        self._table.update({"email_confirmed": True}).eq("email", email).execute()

    def delete_by_email(self, email: str):
        self._table.delete().eq("email", email).execute()


class FundingOpportunitiesRepository(BaseRepository):
    """funding_opportunities — the corpus the matcher scores against. Scouts upsert by url;
    only Lani-verified rows (status='active', verified_ts>0) are matchable."""

    def __init__(self, client):
        super().__init__(client, "funding_opportunities")

    def get_or_none(self, id):
        result = self._table.select("*").eq("id", id).execute()
        return _row(result.data[0]) if result.data else None

    def list_filtered(self, status: str | None = None):
        query = self._table.select("*")
        if status:
            query = query.eq("status", status)
        result = query.order("created_ts", desc=True).execute()
        return _rows(result.data)

    def upsert_by_url(self, **fields):
        result = self._table.upsert(fields, on_conflict="url").execute()
        return _row(result.data[0])


class FundingMatchesRepository(BaseRepository):
    """funding_matches — matcher output per cycle. Upsert-by-(cycle, profile, opportunity)
    so a re-run of a cycle overwrites rather than duplicates."""

    def __init__(self, client):
        super().__init__(client, "funding_matches")

    def upsert_batch(self, rows: list[dict]):
        if not rows:
            return []
        result = self._table.upsert(
            rows, on_conflict="cycle,profile_id,opportunity_id"
        ).execute()
        return _rows(result.data)

    def list_by_cycle(self, cycle: str):
        result = (
            self._table.select("*").eq("cycle", cycle).order("score", desc=True).execute()
        )
        return _rows(result.data)

    def latest_cycle(self):
        result = (
            self._table.select("cycle").order("created_ts", desc=True).limit(1).execute()
        )
        return result.data[0]["cycle"] if result.data else None


class FundingCorrectionsRepository(BaseRepository):
    """funding_corrections — APPEND-ONLY training log (DESIGN §6). Never edit history."""

    def __init__(self, client):
        super().__init__(client, "funding_corrections")

    def list_since(self, since_ts: int | None = None):
        query = self._table.select("*")
        if since_ts:
            query = query.gte("created_ts", since_ts)
        result = query.order("created_ts", desc=False).execute()
        return _rows(result.data)

    def list_by_cycle(self, cycle: str):
        """Chronological corrections for a cycle. Append-only, so the LAST action for a
        (profile, opportunity) is the current decision (the draft builder reduces on this)."""
        result = (
            self._table.select("*").eq("cycle", cycle).order("created_ts", desc=False).execute()
        )
        return _rows(result.data)


class FundingDraftsRepository(BaseRepository):
    """funding_drafts — one row per (cycle, filmmaker) newsletter issue. Also the send log:
    status walks draft -> sent|failed|skipped, and opportunity_ids is the repeat-filter source."""

    def __init__(self, client):
        super().__init__(client, "funding_drafts")

    def upsert_issue(self, **fields):
        """Upsert one issue by (cycle, profile_id) so re-building a cycle refreshes rather
        than duplicates. Resets a previously-built (not yet sent) issue back to draft."""
        result = self._table.upsert(fields, on_conflict="cycle,profile_id").execute()
        return _row(result.data[0]) if result.data else None

    def list_by_cycle(self, cycle: str):
        result = (
            self._table.select("*").eq("cycle", cycle).order("profile_id", desc=False).execute()
        )
        return _rows(result.data)

    def list_sendable(self, cycle: str):
        """Issues in a cycle still awaiting send (status='draft')."""
        result = (
            self._table.select("*").eq("cycle", cycle).eq("status", "draft").execute()
        )
        return _rows(result.data)

    def mark(self, draft_id, **fields):
        """Update send-state fields (status/provider_id/error/sent_ts) on one issue."""
        result = self._table.update(fields).eq("id", draft_id).execute()
        return _row(result.data[0]) if result.data else None

    def list_sent(self):
        """All issues that actually went out — powers the matcher's repeat filter."""
        result = self._table.select("*").eq("status", "sent").execute()
        return _rows(result.data)


class SupabaseDatabase:
    """Main database class. Instantiates Supabase client and all repositories."""

    def __init__(self):
        supabase_project_id = os.environ.get("SUPABASE_PROJECT_ID", "")
        supabase_service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

        if not supabase_project_id or not supabase_service_role_key:
            raise RuntimeError(
                "SUPABASE_PROJECT_ID and SUPABASE_SERVICE_ROLE_KEY must be set"
            )

        supabase_url = f"https://{supabase_project_id}.supabase.co"
        self.client = create_client(supabase_url, supabase_service_role_key)

        self.profiles = ProfilesRepository(self.client)
        self.series = SeriesRepository(self.client)
        self.episodes = EpisodeRepository(self.client)
        self.events = EventsRepository(self.client)
        self.event_registrations = EventRegistrationsRepository(self.client)
        self.bunny_videos = BunnyVideoRepository(self.client)
        self.transactions = TransactionsRepository(self.client)
        self.user_access = UserAccessRepository(self.client)
        self.series_display = SeriesDisplayRepository(self.client)
        self.user_stripe_accounts = UserStripeAccountRepository(self.client)
        self.analytics_events = AnalyticsEventsRepository(self.client)
        self.analytics_errors = AnalyticsErrorsRepository(self.client)
        self.creator_whitelist = CreatorWhitelistRepository(self.client)
        self.filmmaker_waitlist = FilmmakerWaitlistRepository(self.client)
        self.funding_profiles = FundingProfilesRepository(self.client)
        self.funding_opportunities = FundingOpportunitiesRepository(self.client)
        self.funding_matches = FundingMatchesRepository(self.client)
        self.funding_corrections = FundingCorrectionsRepository(self.client)
        self.funding_drafts = FundingDraftsRepository(self.client)
