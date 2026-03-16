"""Tests for profile endpoints."""

TEST_USER_ID = "00000000-0000-0000-0000-000000000001"


class TestCreateProfile:
    def test_create_profile(self, auth_client, mock_db, ns):
        mock_db.profiles.create.return_value = ns(user_id=TEST_USER_ID, username=None)
        resp = auth_client.post("/profiles")
        assert resp.status_code == 200
        data = resp.json()
        assert data["user_id"] == TEST_USER_ID
        assert data["username"] is None
        mock_db.profiles.create.assert_called_once_with(user_id=TEST_USER_ID)

    def test_create_profile_requires_auth(self, client):
        resp = client.post("/profiles")
        assert resp.status_code == 401


class TestGetProfile:
    def test_get_profile(self, auth_client, mock_db, ns):
        mock_db.profiles.get.return_value = ns(user_id=TEST_USER_ID, username="mac")
        resp = auth_client.get("/profiles")
        assert resp.status_code == 200
        assert resp.json()["username"] == "mac"

    def test_get_profile_not_found(self, auth_client, mock_db):
        mock_db.profiles.get.return_value = None
        resp = auth_client.get("/profiles")
        assert resp.status_code == 404

    def test_get_profile_requires_auth(self, client):
        resp = client.get("/profiles")
        assert resp.status_code == 401


class TestUpdateProfile:
    def test_update_profile(self, auth_client, mock_db, ns):
        mock_db.profiles.get.return_value = ns(user_id=TEST_USER_ID, username="old")
        mock_db.profiles.update.return_value = ns(user_id=TEST_USER_ID, username="new")
        resp = auth_client.put("/profiles", json={"username": "new"})
        assert resp.status_code == 200
        assert resp.json()["username"] == "new"
        mock_db.profiles.update.assert_called_once_with(TEST_USER_ID, username="new")

    def test_update_profile_empty_body(self, auth_client, mock_db, ns):
        mock_db.profiles.get.return_value = ns(user_id=TEST_USER_ID, username="old")
        resp = auth_client.put("/profiles", json={})
        assert resp.status_code == 200
        assert resp.json()["username"] == "old"
        mock_db.profiles.update.assert_not_called()

    def test_update_profile_not_found(self, auth_client, mock_db):
        mock_db.profiles.get.return_value = None
        resp = auth_client.put("/profiles", json={"username": "x"})
        assert resp.status_code == 404
