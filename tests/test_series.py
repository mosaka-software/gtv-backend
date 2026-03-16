"""Tests for series endpoints."""


SERIES_FIELDS = dict(
    id=7, owner_id="user-1", title="My Show", description="A show", created_ts=1000,
    seasons=None, fundraise_baseline=None,
)


class TestCreateSeries:
    def test_create_series(self, client, mock_db, ns):
        mock_db.series.create.return_value = ns(**SERIES_FIELDS)
        resp = client.post("/series", json={
            "owner_id": "user-1", "title": "My Show", "description": "A show",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["id"] == 7
        assert data["title"] == "My Show"

    def test_create_series_missing_title(self, client):
        resp = client.post("/series", json={"owner_id": "user-1"})
        assert resp.status_code == 422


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

    def test_get_series_by_owner(self, client, mock_db, ns):
        mock_db.series.list_by_owner.return_value = [ns(**SERIES_FIELDS)]
        resp = client.get("/series/user-1")
        assert resp.status_code == 200
        assert len(resp.json()) == 1


class TestUpdateSeries:
    def test_update_series(self, client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        updated = {**SERIES_FIELDS, "title": "New Title"}
        mock_db.series.update.return_value = ns(**updated)

        resp = client.put("/series/7", json={"title": "New Title"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "New Title"
        mock_db.series.update.assert_called_once_with(7, title="New Title")

    def test_update_series_empty_body(self, client, mock_db, ns):
        mock_db.series.get.return_value = ns(**SERIES_FIELDS)
        resp = client.put("/series/7", json={})
        assert resp.status_code == 200
        mock_db.series.update.assert_not_called()

    def test_update_series_not_found(self, client, mock_db):
        mock_db.series.get.side_effect = IndexError("not found")
        resp = client.put("/series/7", json={"title": "X"})
        assert resp.status_code == 404
