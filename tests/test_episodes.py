"""Tests for episode endpoints."""

from types import SimpleNamespace


TEST_USER_ID = "00000000-0000-0000-0000-000000000001"


EPISODE_FIELDS = dict(
    id=10, series_id=7, title="Ep 1", description="First episode",
    rank=0, price=None, currency="usd", season=None, hidden=False,
    release_type="immediate", release_kwargs=None, released=True,
    released_ts=1000, created_ts=900,
)

SERIES_FIELDS = dict(
    id=7, owner_id=TEST_USER_ID, title="Show", description="",
    seasons=None, fundraise_baseline=None, created_ts=800,
)


def _ns(**kwargs):
    return SimpleNamespace(**kwargs)


class TestCreateEpisode:
    def test_create_episode(self, auth_client, mock_db, mock_bunny):
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.episodes.create_with_release.return_value = _ns(**EPISODE_FIELDS)
        resp = auth_client.post("/episode", json={
            "series_id": 7, "title": "Ep 1", "description": "First episode",
            "bunny_id": "vid-abc",
        })
        assert resp.status_code == 201
        mock_db.bunny_videos.update_by_bunny_id.assert_called_once_with(
            "vid-abc", episode_id=10,
        )

    def test_create_episode_requires_auth(self, client):
        resp = client.post("/episode", json={
            "series_id": 7, "title": "Ep 1", "description": "First episode",
            "bunny_id": "vid-abc",
        })
        assert resp.status_code == 401

    def test_create_episode_forbidden(self, auth_client, mock_db, mock_bunny):
        """Cannot create an episode on a series you don't own."""
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)
        resp = auth_client.post("/episode", json={
            "series_id": 7, "title": "Ep 1", "description": "First episode",
            "bunny_id": "vid-abc",
        })
        assert resp.status_code == 403

    def test_create_episode_invalid_currency(self, auth_client, mock_db, mock_bunny):
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        resp = auth_client.post("/episode", json={
            "series_id": 7, "title": "Ep", "description": "D",
            "bunny_id": "vid-1", "currency": "xyz",
        })
        assert resp.status_code == 400
        assert "Invalid currency" in resp.json()["error"]

    def test_create_episode_missing_fields(self, auth_client):
        resp = auth_client.post("/episode", json={"series_id": 7})
        assert resp.status_code == 422


class TestUpdateEpisode:
    def test_update_episode(self, auth_client, mock_db):
        mock_db.episodes.get.return_value = _ns(**EPISODE_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        updated = {**EPISODE_FIELDS, "title": "Updated"}
        mock_db.episodes.update.return_value = _ns(**updated)

        resp = auth_client.put("/episode/10", json={"title": "Updated"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "Updated"

    def test_update_episode_requires_auth(self, client):
        resp = client.put("/episode/10", json={"title": "Updated"})
        assert resp.status_code == 401

    def test_update_episode_forbidden(self, auth_client, mock_db):
        """Non-owner cannot update an episode."""
        mock_db.episodes.get.return_value = _ns(**EPISODE_FIELDS)
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)
        resp = auth_client.put("/episode/10", json={"title": "Updated"})
        assert resp.status_code == 403

    def test_update_episode_not_found(self, auth_client, mock_db):
        mock_db.episodes.get.side_effect = IndexError("not found")
        resp = auth_client.put("/episode/10", json={"title": "X"})
        assert resp.status_code == 404

    def test_update_episode_empty_body(self, auth_client, mock_db):
        mock_db.episodes.get.return_value = _ns(**EPISODE_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        resp = auth_client.put("/episode/10", json={})
        assert resp.status_code == 200
        mock_db.episodes.update.assert_not_called()


class TestDeleteEpisode:
    def test_delete_episode(self, auth_client, mock_db):
        mock_db.episodes.get.return_value = _ns(**EPISODE_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        resp = auth_client.delete("/episode/10")
        assert resp.status_code == 200
        mock_db.episodes.update.assert_called_once_with(10, status="deleted")

    def test_delete_episode_requires_auth(self, client):
        resp = client.delete("/episode/10")
        assert resp.status_code == 401

    def test_delete_episode_forbidden(self, auth_client, mock_db):
        """Non-owner cannot delete an episode."""
        mock_db.episodes.get.return_value = _ns(**EPISODE_FIELDS)
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)
        resp = auth_client.delete("/episode/10")
        assert resp.status_code == 403

    def test_delete_episode_not_found(self, auth_client, mock_db):
        mock_db.episodes.get.side_effect = IndexError("not found")
        resp = auth_client.delete("/episode/10")
        assert resp.status_code == 404


class TestGetEpisodesBySeriesId:
    def test_get_episodes(self, client, mock_db):
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.transactions.get_series_total.return_value = 0
        mock_db.episodes.list_by_series.return_value = (
            [_ns(**EPISODE_FIELDS)],
            None,  # new_baseline unchanged
        )

        resp = client.get("/episodes/7")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["id"] == 10

    def test_get_episodes_with_user_access(self, client, mock_db):
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.transactions.get_series_total.return_value = 0
        mock_db.episodes.list_by_series.return_value = ([_ns(**EPISODE_FIELDS)], None)
        mock_db.user_access.get_accessible_content_ids.return_value = [10]

        resp = client.get("/episodes/7?user_id=user-1")
        assert resp.status_code == 200
        assert resp.json()[0]["has_access"] is True

    def test_get_episodes_with_fundraise_fields(self, client, mock_db):
        ep = _ns(**EPISODE_FIELDS, fundraise_start=0, fundraise_end=5000, fundraise_progress=0.4)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.transactions.get_series_total.return_value = 2000
        mock_db.episodes.list_by_series.return_value = ([ep], None)

        resp = client.get("/episodes/7")
        assert resp.status_code == 200
        data = resp.json()[0]
        assert data["fundraise_start"] == 0
        assert data["fundraise_end"] == 5000
        assert data["fundraise_progress"] == 0.4


class TestGetEpisodeStreamUrl:
    def test_get_stream_url(self, auth_client, mock_db, mock_bunny):
        mock_db.episodes.get.return_value = _ns(**{**EPISODE_FIELDS, "price": None})
        mock_db.bunny_videos.get_by_episode.return_value = _ns(bunny_id="vid-abc")
        mock_bunny.signed_stream_url.return_value = "https://example.com/stream.m3u8"

        resp = auth_client.get("/episode/stream/10")
        assert resp.status_code == 200
        assert resp.json()["url"] == "https://example.com/stream.m3u8"

    def test_stream_url_access_denied(self, auth_client, mock_db, mock_bunny):
        mock_db.episodes.get.return_value = _ns(**{**EPISODE_FIELDS, "price": 500})
        mock_db.user_access.has_access.return_value = False

        resp = auth_client.get("/episode/stream/10")
        assert resp.status_code == 403

    def test_stream_url_owner_bypass(self, auth_client, mock_db, mock_bunny):
        """Series owner can stream a paid episode without user_access."""
        mock_db.episodes.get.return_value = _ns(**{**EPISODE_FIELDS, "price": 500})
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)  # owner_id == TEST_USER_ID
        mock_db.bunny_videos.get_by_episode.return_value = _ns(bunny_id="vid-abc")
        mock_bunny.signed_stream_url.return_value = "https://example.com/stream.m3u8"

        resp = auth_client.get("/episode/stream/10")
        assert resp.status_code == 200
        assert resp.json()["url"] == "https://example.com/stream.m3u8"
        mock_db.user_access.has_access.assert_not_called()

    def test_stream_url_not_found(self, auth_client, mock_db, mock_bunny):
        mock_db.episodes.get.side_effect = IndexError("not found")
        resp = auth_client.get("/episode/stream/10")
        assert resp.status_code == 404

    def test_stream_url_requires_auth(self, client, mock_db):
        resp = client.get("/episode/stream/10")
        assert resp.status_code == 401
