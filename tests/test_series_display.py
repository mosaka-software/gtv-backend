"""Tests for series_display endpoints."""


TEST_USER_ID = "00000000-0000-0000-0000-000000000001"


DISPLAY_FIELDS = dict(id=1, series_id=7, cover_url=None, template=None, page_config=None)

SERIES_FIELDS = dict(
    id=7, owner_id=TEST_USER_ID, title="Show", description="",
    slug="show", seasons=None, fundraise_baseline=None, created_ts=1000,
)


class TestGetSeriesDisplay:
    def test_get_existing_display(self, client, mock_db, ns):
        mock_db.series_display.get_by_series.return_value = ns(id=1, series_id=7, cover_url="https://example.com/cover.jpg")
        resp = client.get("/series/7/display")
        assert resp.status_code == 200
        data = resp.json()
        assert data["series_id"] == 7
        assert data["cover_url"] == "https://example.com/cover.jpg"

    def test_get_display_auto_creates(self, client, mock_db, ns):
        """When no display record exists, GET should create one with defaults."""
        mock_db.series_display.get_by_series.return_value = None
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.create.return_value = ns(**DISPLAY_FIELDS)
        resp = client.get("/series/7/display")
        assert resp.status_code == 200
        mock_db.series_display.create.assert_called_once_with(series_id=7)

    def test_get_display_series_not_found(self, client, mock_db):
        mock_db.series_display.get_by_series.return_value = None
        mock_db.series.get.side_effect = IndexError("not found")
        resp = client.get("/series/999/display")
        assert resp.status_code == 404


class TestUpdateSeriesDisplay:
    def test_update_cover_url(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.get_by_series.return_value = ns(**DISPLAY_FIELDS)
        updated = {**DISPLAY_FIELDS, "cover_url": "https://example.com/new.jpg"}
        mock_db.series_display.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7/display", json={"cover_url": "https://example.com/new.jpg"})
        assert resp.status_code == 200
        assert resp.json()["cover_url"] == "https://example.com/new.jpg"
        mock_db.series_display.update.assert_called_once()

    def test_update_requires_auth(self, client):
        resp = client.put("/series/7/display", json={"cover_url": "https://example.com/new.jpg"})
        assert resp.status_code == 401

    def test_update_forbidden(self, auth_client, mock_db, ns):
        """Non-owner cannot update display settings."""
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = ns(**other_series)
        resp = auth_client.put("/series/7/display", json={"cover_url": "https://example.com/new.jpg"})
        assert resp.status_code == 403

    def test_update_empty_body(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.get_by_series.return_value = ns(**DISPLAY_FIELDS)
        resp = auth_client.put("/series/7/display", json={})
        assert resp.status_code == 200
        mock_db.series_display.update.assert_not_called()

    def test_update_creates_if_missing(self, auth_client, mock_db, ns):
        """PUT auto-creates the display record if it doesn't exist yet."""
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.get_by_series.return_value = None
        created = {**DISPLAY_FIELDS, "cover_url": "https://example.com/cover.jpg"}
        mock_db.series_display.create.return_value = ns(**DISPLAY_FIELDS)
        mock_db.series_display.update.return_value = ns(**created)

        resp = auth_client.put("/series/7/display", json={"cover_url": "https://example.com/cover.jpg"})
        assert resp.status_code == 200
        mock_db.series_display.create.assert_called_once_with(series_id=7)

    def test_update_series_not_found(self, auth_client, mock_db):
        mock_db.series.get.side_effect = IndexError("not found")
        resp = auth_client.put("/series/999/display", json={"cover_url": "https://example.com/cover.jpg"})
        assert resp.status_code == 404

    def test_clear_cover_url(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.get_by_series.return_value = ns(id=1, series_id=7, cover_url="https://example.com/old.jpg", template=None)
        updated = {**DISPLAY_FIELDS, "cover_url": None}
        mock_db.series_display.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7/display", json={"cover_url": None})
        assert resp.status_code == 200
        assert resp.json()["cover_url"] is None

    def test_update_template(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.get_by_series.return_value = ns(**DISPLAY_FIELDS)
        updated = {**DISPLAY_FIELDS, "template": "series"}
        mock_db.series_display.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7/display", json={"template": "series"})
        assert resp.status_code == 200
        assert resp.json()["template"] == "series"

    def test_get_display_includes_template(self, client, mock_db, ns):
        mock_db.series_display.get_by_series.return_value = ns(
            id=1, series_id=7, cover_url=None, template="film", page_config=None
        )
        resp = client.get("/series/7/display")
        assert resp.status_code == 200
        assert resp.json()["template"] == "film"

    def test_update_page_config(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series_display.get_by_series.return_value = ns(**DISPLAY_FIELDS)
        config = {"widgets": [{"type": "hero", "x": 0, "y": 0, "w": 12, "h": 6}]}
        updated = {**DISPLAY_FIELDS, "page_config": config}
        mock_db.series_display.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7/display", json={"page_config": config})
        assert resp.status_code == 200
        assert resp.json()["page_config"] == config

    def test_update_page_config_does_not_affect_cover(self, auth_client, mock_db, ns):
        """Updating page_config should not clear cover_url."""
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        existing = {**DISPLAY_FIELDS, "cover_url": "https://example.com/cover.jpg"}
        mock_db.series_display.get_by_series.return_value = ns(**existing)
        config = {"widgets": []}
        updated = {**existing, "page_config": config}
        mock_db.series_display.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7/display", json={"page_config": config})
        assert resp.status_code == 200
        assert resp.json()["cover_url"] == "https://example.com/cover.jpg"

    def test_get_display_includes_page_config(self, client, mock_db, ns):
        config = {"widgets": [{"type": "episodes", "x": 0, "y": 0, "w": 6, "h": 8}]}
        mock_db.series_display.get_by_series.return_value = ns(
            id=1, series_id=7, cover_url=None, template=None, page_config=config
        )
        resp = client.get("/series/7/display")
        assert resp.status_code == 200
        assert resp.json()["page_config"] == config
