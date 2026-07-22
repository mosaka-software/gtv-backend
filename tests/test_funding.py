"""Tests for the Sow Fund Radar funding intake endpoints (routes/funding.py).

Covers: public create + upsert-by-email, the demographics consent gate, required-field
validation, dashboard-password export, and the tokenized confirm/unsubscribe/delete paths.
"""
import os

os.environ["DASHBOARD_PASSWORD"] = "test-dash-pw"
os.environ["FUNDING_TOKEN_SECRET"] = "test-funding-secret"

from routes.funding import _make_token  # noqa: E402

DASH = {"X-Dashboard-Password": "test-dash-pw"}

BASE = {
    "name": "Maya Johnson",
    "email": "Maya@Example.com",
    "location_country": "US",
    "career_stage": "emerging",
    "project_logline": "A doc short on Black maternal health in the rural South.",
    "project_stage": "post",
}


class TestCreateFundingProfile:
    def test_create_minimal(self, client, mock_db, ns):
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=1)
        r = client.post("/funding/profiles", json=BASE)
        assert r.status_code == 201
        assert r.json()["id"] == 1
        _, kwargs = mock_db.funding_profiles.upsert_by_email.call_args
        assert kwargs["email"] == "maya@example.com"  # normalized lower/stripped

    def test_upsert_same_email_twice(self, client, mock_db, ns):
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=7)
        r1 = client.post("/funding/profiles", json=BASE)
        r2 = client.post("/funding/profiles", json=BASE)
        assert r1.status_code == 201 and r2.status_code == 201
        assert mock_db.funding_profiles.upsert_by_email.call_count == 2

    def test_missing_required_field_422(self, client, mock_db):
        body = dict(BASE)
        del body["project_logline"]
        r = client.post("/funding/profiles", json=body)
        assert r.status_code == 422

    def test_demographics_without_consent_rejected(self, client, mock_db):
        body = dict(BASE, demographics=["black", "women"], consent_demographics=False)
        r = client.post("/funding/profiles", json=body)
        assert r.status_code == 400
        mock_db.funding_profiles.upsert_by_email.assert_not_called()

    def test_demographics_with_consent_stored(self, client, mock_db, ns):
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=2)
        body = dict(BASE, demographics=["black", "women"], consent_demographics=True)
        r = client.post("/funding/profiles", json=body)
        assert r.status_code == 201
        _, kwargs = mock_db.funding_profiles.upsert_by_email.call_args
        assert kwargs["demographics"] == ["black", "women"]
        assert kwargs["consent_demographics"] is True

    def test_no_consent_forces_empty_demographics(self, client, mock_db, ns):
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=3)
        r = client.post("/funding/profiles", json=BASE)
        assert r.status_code == 201
        _, kwargs = mock_db.funding_profiles.upsert_by_email.call_args
        assert kwargs["demographics"] == []


class TestListFundingProfiles:
    def test_requires_dashboard_password(self, client, mock_db):
        assert client.get("/funding/profiles").status_code == 403
        assert client.get("/funding/profiles", headers={"X-Dashboard-Password": "wrong"}).status_code == 403

    def test_list_with_password(self, client, mock_db, ns):
        mock_db.funding_profiles.list_all.return_value = [
            ns(id=1, email="a@x.com", name="A", location_country="US", career_stage="emerging",
               formats=[], genres=[], past_work_links=[], funding_use=[],
               project_logline="x", project_stage="post", fiscal_sponsor="no",
               demographics=[], consent_demographics=False, email_confirmed=False,
               status="active", created_ts=123, location_city=None, location_region=None,
               track_record=None, budget_range_cents=None, seeking_cents=None,
               communities_themes=None, favorite_brands=None, can_travel=None,
               notes=None, user_id=None),
        ]
        r = client.get("/funding/profiles", headers=DASH)
        assert r.status_code == 200
        assert r.json()[0]["email"] == "a@x.com"


class TestTokenizedEndpoints:
    def test_confirm_valid_token(self, client, mock_db):
        tok = _make_token("maya@example.com")
        r = client.get(f"/funding/profiles/confirm?e=maya@example.com&t={tok}")
        assert r.status_code == 200
        mock_db.funding_profiles.set_confirmed.assert_called_once_with("maya@example.com")

    def test_confirm_invalid_token(self, client, mock_db):
        r = client.get("/funding/profiles/confirm?e=maya@example.com&t=deadbeef")
        assert r.status_code == 403
        mock_db.funding_profiles.set_confirmed.assert_not_called()

    def test_unsubscribe_valid_token(self, client, mock_db):
        tok = _make_token("maya@example.com")
        r = client.put(f"/funding/profiles/unsubscribe?e=maya@example.com&t={tok}")
        assert r.status_code == 200
        mock_db.funding_profiles.set_status.assert_called_once_with("maya@example.com", "unsubscribed")

    def test_delete_valid_token(self, client, mock_db):
        tok = _make_token("maya@example.com")
        r = client.delete(f"/funding/profiles?e=maya@example.com&t={tok}")
        assert r.status_code == 200
        mock_db.funding_profiles.delete_by_email.assert_called_once_with("maya@example.com")

    def test_delete_invalid_token(self, client, mock_db):
        r = client.delete("/funding/profiles?e=maya@example.com&t=nope")
        assert r.status_code == 403
        mock_db.funding_profiles.delete_by_email.assert_not_called()
