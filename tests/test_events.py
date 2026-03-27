"""Tests for event endpoints."""

from types import SimpleNamespace


TEST_USER_ID = "00000000-0000-0000-0000-000000000001"

SERIES_FIELDS = dict(
    id=7, owner_id=TEST_USER_ID, title="Show", description="",
    seasons=None, fundraise_baseline=None, slug="show", created_ts=800,
)

EVENT_FIELDS = dict(
    id=20, series_id=7, creator_id=TEST_USER_ID,
    title="Live Show", description="A live event",
    venue_name="The Venue", venue_address="123 Main St",
    start_ts=2000000000, end_ts=2000003600,
    capacity=100, price=0, currency="usd",
    status="active", created_ts=900,
)

REGISTRATION_FIELDS = dict(
    id=1, event_id=20, user_id=TEST_USER_ID,
    ticket_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    price_paid=0, currency="usd", status="active",
    transaction_id=None, created_ts=1000,
)


def _ns(**kwargs):
    return SimpleNamespace(**kwargs)


class TestCreateEvent:
    def test_create_event(self, auth_client, mock_db):
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.events.create.return_value = _ns(**EVENT_FIELDS)
        mock_db.event_registrations.count_by_event.return_value = 0

        resp = auth_client.post("/events", json={
            "series_id": 7, "title": "Live Show", "description": "A live event",
            "venue_name": "The Venue", "venue_address": "123 Main St",
            "start_ts": 2000000000, "end_ts": 2000003600,
        })
        assert resp.status_code == 201
        assert resp.json()["title"] == "Live Show"
        assert resp.json()["tickets_sold"] == 0

    def test_create_event_requires_auth(self, client):
        resp = client.post("/events", json={
            "series_id": 7, "title": "Live Show", "description": "D",
            "venue_name": "V", "start_ts": 2000000000, "end_ts": 2000003600,
        })
        assert resp.status_code == 401

    def test_create_event_forbidden(self, auth_client, mock_db):
        """Cannot create an event on a series you don't own."""
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)
        resp = auth_client.post("/events", json={
            "series_id": 7, "title": "Live Show", "description": "D",
            "venue_name": "V", "start_ts": 2000000000, "end_ts": 2000003600,
        })
        assert resp.status_code == 403

    def test_create_event_missing_fields(self, auth_client):
        resp = auth_client.post("/events", json={"series_id": 7})
        assert resp.status_code == 422


class TestUpdateEvent:
    def test_update_event(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        updated = {**EVENT_FIELDS, "title": "Updated Show"}
        mock_db.events.update.return_value = _ns(**updated)
        mock_db.event_registrations.count_by_event.return_value = 5

        resp = auth_client.put("/events/20", json={"title": "Updated Show"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "Updated Show"
        assert resp.json()["tickets_sold"] == 5

    def test_update_event_requires_auth(self, client):
        resp = client.put("/events/20", json={"title": "Updated"})
        assert resp.status_code == 401

    def test_update_event_forbidden(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)
        resp = auth_client.put("/events/20", json={"title": "Updated"})
        assert resp.status_code == 403

    def test_update_event_not_found(self, auth_client, mock_db):
        mock_db.events.get.side_effect = IndexError("not found")
        resp = auth_client.put("/events/20", json={"title": "X"})
        assert resp.status_code == 404

    def test_update_event_empty_body(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.event_registrations.count_by_event.return_value = 0
        resp = auth_client.put("/events/20", json={})
        assert resp.status_code == 200
        mock_db.events.update.assert_not_called()


class TestDeleteEvent:
    def test_delete_event(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        resp = auth_client.delete("/events/20")
        assert resp.status_code == 200
        mock_db.events.update.assert_called_once_with(20, status="cancelled")

    def test_delete_event_requires_auth(self, client):
        resp = client.delete("/events/20")
        assert resp.status_code == 401

    def test_delete_event_forbidden(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)
        resp = auth_client.delete("/events/20")
        assert resp.status_code == 403

    def test_delete_event_not_found(self, auth_client, mock_db):
        mock_db.events.get.side_effect = IndexError("not found")
        resp = auth_client.delete("/events/20")
        assert resp.status_code == 404


class TestListEvents:
    def test_list_events_by_series(self, client, mock_db):
        mock_db.events.list_by_series.return_value = [_ns(**EVENT_FIELDS)]
        mock_db.event_registrations.count_by_event.return_value = 3

        resp = client.get("/events/series/7")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["id"] == 20
        assert data[0]["tickets_sold"] == 3


class TestGetEvent:
    def test_get_event(self, client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.event_registrations.count_by_event.return_value = 10

        resp = client.get("/events/20")
        assert resp.status_code == 200
        assert resp.json()["id"] == 20
        assert resp.json()["tickets_sold"] == 10

    def test_get_event_not_found(self, client, mock_db):
        mock_db.events.get.side_effect = IndexError("not found")
        resp = client.get("/events/20")
        assert resp.status_code == 404


class TestRegister:
    def test_register_free_event(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.event_registrations.get_by_event_and_user.return_value = None
        mock_db.event_registrations.create_registration.return_value = _ns(**REGISTRATION_FIELDS)

        resp = auth_client.post("/events/20/register")
        assert resp.status_code == 200
        assert resp.json()["ticket_id"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    def test_register_already_registered(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.event_registrations.get_by_event_and_user.return_value = _ns(**REGISTRATION_FIELDS)

        resp = auth_client.post("/events/20/register")
        assert resp.status_code == 200
        assert resp.json()["ticket_id"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        mock_db.event_registrations.create_registration.assert_not_called()

    def test_register_paid_event_rejected(self, auth_client, mock_db):
        paid_event = {**EVENT_FIELDS, "price": 2500}
        mock_db.events.get.return_value = _ns(**paid_event)

        resp = auth_client.post("/events/20/register")
        assert resp.status_code == 400
        assert "checkout" in resp.json()["error"].lower()

    def test_register_event_not_found(self, auth_client, mock_db):
        mock_db.events.get.side_effect = IndexError("not found")
        resp = auth_client.post("/events/20/register")
        assert resp.status_code == 404

    def test_register_requires_auth(self, client):
        resp = client.post("/events/20/register")
        assert resp.status_code == 401

    def test_register_past_event(self, auth_client, mock_db):
        past_event = {**EVENT_FIELDS, "end_ts": 1000}
        mock_db.events.get.return_value = _ns(**past_event)

        resp = auth_client.post("/events/20/register")
        assert resp.status_code == 400
        assert "ended" in resp.json()["error"].lower()


class TestGetRegistrations:
    def test_get_registrations(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)
        mock_db.event_registrations.list_by_event.return_value = [_ns(**REGISTRATION_FIELDS)]

        resp = auth_client.get("/events/20/registrations")
        assert resp.status_code == 200
        assert len(resp.json()) == 1
        assert resp.json()[0]["ticket_id"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    def test_get_registrations_forbidden(self, auth_client, mock_db):
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        other_series = {**SERIES_FIELDS, "owner_id": "other-user"}
        mock_db.series.get.return_value = _ns(**other_series)

        resp = auth_client.get("/events/20/registrations")
        assert resp.status_code == 403

    def test_get_registrations_requires_auth(self, client):
        resp = client.get("/events/20/registrations")
        assert resp.status_code == 401


class TestMyTickets:
    def test_get_my_tickets(self, auth_client, mock_db):
        mock_db.event_registrations.list_by_user.return_value = [_ns(**REGISTRATION_FIELDS)]
        mock_db.events.get.return_value = _ns(**EVENT_FIELDS)
        mock_db.series.get.return_value = _ns(**SERIES_FIELDS)

        resp = auth_client.get("/events/my-tickets")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["event_title"] == "Live Show"
        assert data[0]["event_status"] == "active"
        assert data[0]["series_title"] == "Show"
        assert data[0]["ticket_id"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    def test_get_my_tickets_requires_auth(self, client):
        resp = client.get("/events/my-tickets")
        assert resp.status_code == 401
