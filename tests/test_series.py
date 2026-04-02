"""Tests for series endpoints."""


TEST_USER_ID = "00000000-0000-0000-0000-000000000001"

SERIES_FIELDS = dict(
    id=7, owner_id=TEST_USER_ID, title="My Show", description="A show", created_ts=1000,
    seasons=None, fundraise_baseline=None, slug="my-show-7",
)


class TestCreateSeries:
    def test_create_series(self, auth_client, mock_db, ns):
        mock_db.series.get_by_slug.side_effect = IndexError("not found")
        mock_db.series.create.return_value = ns(**SERIES_FIELDS)
        resp = auth_client.post("/series", json={
            "title": "My Show", "description": "A show", "slug": "my-show",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["id"] == 7
        assert data["title"] == "My Show"
        assert data["slug"] == "my-show-7"
        # Verify owner_id was derived from JWT, not request body
        mock_db.series.create.assert_called_once_with(
            owner_id=TEST_USER_ID, title="My Show", description="A show", slug="my-show",
        )

    def test_create_series_requires_auth(self, client):
        resp = client.post("/series", json={
            "title": "My Show", "slug": "my-show",
        })
        assert resp.status_code == 401

    def test_create_series_missing_title(self, auth_client):
        resp = auth_client.post("/series", json={"slug": "my-show"})
        assert resp.status_code == 422

    def test_create_series_missing_slug(self, auth_client):
        resp = auth_client.post("/series", json={"title": "My Show"})
        assert resp.status_code == 422

    def test_create_series_invalid_slug(self, auth_client):
        resp = auth_client.post("/series", json={
            "title": "My Show", "slug": "MY SHOW!",
        })
        assert resp.status_code == 400

    def test_create_series_reserved_slug(self, auth_client):
        resp = auth_client.post("/series", json={
            "title": "My Show", "slug": "profile",
        })
        assert resp.status_code == 400

    def test_create_series_with_cover_url(self, auth_client, mock_db, ns):
        mock_db.series.get_by_slug.side_effect = IndexError("not found")
        mock_db.series.create.return_value = ns(**SERIES_FIELDS)
        resp = auth_client.post("/series", json={
            "title": "My Show", "description": "A show", "slug": "my-show",
            "cover_url": "https://example.com/cover.jpg",
        })
        assert resp.status_code == 201
        mock_db.series_display.create.assert_called_once_with(
            series_id=7, cover_url="https://example.com/cover.jpg",
        )

    def test_create_series_without_cover_url(self, auth_client, mock_db, ns):
        mock_db.series.get_by_slug.side_effect = IndexError("not found")
        mock_db.series.create.return_value = ns(**SERIES_FIELDS)
        resp = auth_client.post("/series", json={
            "title": "My Show", "description": "A show", "slug": "my-show",
        })
        assert resp.status_code == 201
        mock_db.series_display.create.assert_not_called()

    def test_create_series_duplicate_slug(self, auth_client, mock_db, ns):
        mock_db.series.get_by_slug.return_value = ns(**SERIES_FIELDS)
        resp = auth_client.post("/series", json={
            "title": "My Show", "slug": "my-show-7",
        })
        assert resp.status_code == 409


class TestGetSeries:
    def test_get_all_series(self, client, mock_db, ns):
        mock_db.series.list_all.return_value = [ns(**SERIES_FIELDS)]
        resp = client.get("/series")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_get_series_by_id(self, client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        resp = client.get("/series/by-id/7")
        assert resp.status_code == 200
        assert resp.json()["id"] == 7

    def test_get_series_by_id_not_found(self, client, mock_db):
        mock_db.series.get.side_effect = IndexError("not found")
        resp = client.get("/series/by-id/999")
        assert resp.status_code == 404

    def test_get_series_by_slug(self, client, mock_db, ns):
        mock_db.series.get_by_slug.return_value = ns(**SERIES_FIELDS)
        resp = client.get("/series/by-slug/my-show-7")
        assert resp.status_code == 200
        assert resp.json()["slug"] == "my-show-7"

    def test_get_series_by_slug_not_found(self, client, mock_db):
        mock_db.series.get_by_slug.side_effect = IndexError("not found")
        resp = client.get("/series/by-slug/nonexistent")
        assert resp.status_code == 404

    def test_get_series_by_owner(self, client, mock_db, ns):
        mock_db.series.list_by_owner.return_value = [ns(**SERIES_FIELDS)]
        resp = client.get(f"/series/{TEST_USER_ID}")
        assert resp.status_code == 200
        assert len(resp.json()) == 1


class TestUpdateSeries:
    def test_update_series(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        updated = {**SERIES_FIELDS, "title": "New Title"}
        mock_db.series.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7", json={"title": "New Title"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "New Title"
        mock_db.series.update.assert_called_once_with(7, title="New Title")

    def test_update_series_requires_auth(self, client):
        resp = client.put("/series/7", json={"title": "New Title"})
        assert resp.status_code == 401

    def test_update_series_forbidden(self, auth_client, mock_db, ns):
        """Non-owner cannot update a series."""
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = ns(**other_series)
        resp = auth_client.put("/series/7", json={"title": "New Title"})
        assert resp.status_code == 403

    def test_update_series_slug(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        mock_db.series.get_by_slug.side_effect = IndexError("not found")
        updated = {**SERIES_FIELDS, "slug": "new-slug"}
        mock_db.series.update.return_value = ns(**updated)

        resp = auth_client.put("/series/7", json={"slug": "new-slug"})
        assert resp.status_code == 200
        assert resp.json()["slug"] == "new-slug"

    def test_update_series_duplicate_slug(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        other = {**SERIES_FIELDS, "id": 99, "slug": "taken-slug"}
        mock_db.series.get_by_slug.return_value = ns(**other)

        resp = auth_client.put("/series/7", json={"slug": "taken-slug"})
        assert resp.status_code == 409

    def test_update_series_empty_body(self, auth_client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        resp = auth_client.put("/series/7", json={})
        assert resp.status_code == 200
        mock_db.series.update.assert_not_called()

    def test_update_series_not_found(self, auth_client, mock_db):
        mock_db.series.get.side_effect = IndexError("not found")
        resp = auth_client.put("/series/7", json={"title": "X"})
        assert resp.status_code == 404
