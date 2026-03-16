"""Tests for Pydantic schemas — validation, defaults, and exclude_unset behaviour."""

import pytest
from pydantic import ValidationError

from app.schemas import (
    Currency,
    CreateSeriesBody,
    UpdateSeriesBody,
    CreateEpisodeBody,
    UpdateEpisodeBody,
    EpisodeResponse,
    EpisodeListItem,
    ProfileResponse,
    UpdateProfileBody,
    SeriesResponse,
)


# ---------------------------------------------------------------------------
# Currency
# ---------------------------------------------------------------------------


class TestCurrency:
    def test_valid_currencies(self):
        for code in ("usd", "eur", "gbp", "cad", "aud", "jpy"):
            assert Currency.is_valid(code)

    def test_invalid_currency(self):
        assert not Currency.is_valid("xyz")
        assert not Currency.is_valid("")


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


class TestProfileSchemas:
    def test_profile_response_minimal(self):
        p = ProfileResponse(user_id="abc-123")
        assert p.user_id == "abc-123"
        assert p.username is None

    def test_update_profile_exclude_unset(self):
        body = UpdateProfileBody()
        assert body.model_dump(exclude_unset=True) == {}

        body = UpdateProfileBody(username="new_name")
        assert body.model_dump(exclude_unset=True) == {"username": "new_name"}


# ---------------------------------------------------------------------------
# Series
# ---------------------------------------------------------------------------


class TestSeriesSchemas:
    def test_create_series_requires_owner_and_title(self):
        with pytest.raises(ValidationError):
            CreateSeriesBody()

        s = CreateSeriesBody(owner_id="user-1", title="My Show")
        assert s.description == ""

    def test_update_series_exclude_unset(self):
        body = UpdateSeriesBody(title="New Title")
        dumped = body.model_dump(exclude_unset=True)
        assert dumped == {"title": "New Title"}
        assert "description" not in dumped

    def test_series_response(self):
        s = SeriesResponse(
            id=1, owner_id="user-1", title="T", description="D", created_ts=1000
        )
        assert s.seasons is None
        assert s.fundraise_baseline is None


# ---------------------------------------------------------------------------
# Episodes
# ---------------------------------------------------------------------------


class TestEpisodeSchemas:
    def test_create_episode_defaults(self):
        ep = CreateEpisodeBody(
            series_id=1, title="Ep1", description="desc", bunny_id="vid-1"
        )
        assert ep.rank == 0
        assert ep.price is None
        assert ep.currency == "usd"
        assert ep.release_type == "immediate"
        assert ep.release_params == {}
        assert ep.hidden is False

    def test_create_episode_requires_fields(self):
        with pytest.raises(ValidationError):
            CreateEpisodeBody(series_id=1, title="T")

    def test_update_episode_exclude_unset(self):
        body = UpdateEpisodeBody(title="Changed", hidden=True)
        dumped = body.model_dump(exclude_unset=True)
        assert dumped == {"title": "Changed", "hidden": True}
        assert "rank" not in dumped

    def test_episode_list_item_with_computed_fields(self):
        item = EpisodeListItem(
            id=1,
            series_id=1,
            title="T",
            description="D",
            created_ts=1000,
            fundraise_start=500,
            fundraise_end=1000,
            fundraise_progress=0.5,
            has_access=True,
        )
        assert item.fundraise_progress == 0.5
        assert item.has_access is True

    def test_episode_list_item_without_computed_fields(self):
        item = EpisodeListItem(
            id=1, series_id=1, title="T", description="D", created_ts=1000
        )
        assert item.fundraise_start is None
        assert item.has_access is None
