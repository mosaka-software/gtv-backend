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


class TestReturningVisitor:
    """Re-submitting the form updates inputs. A confirmed filmmaker must not be forced to
    re-confirm; new / unconfirmed emails still go through double-opt-in."""

    def test_new_signup_sends_confirmation(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_profiles.get_by_email.return_value = None
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=1)
        with patch.object(F, 'send_funding_confirmation_email') as send_mock:
            r = client.post('/funding/profiles', json=BASE)
        assert r.status_code == 201 and r.json() == {"id": 1, "confirmed": False}
        send_mock.assert_called_once()

    def test_returning_confirmed_updates_without_reconfirming(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_profiles.get_by_email.return_value = ns(id=1, email_confirmed=True)
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=1)
        with patch.object(F, 'send_funding_confirmation_email') as send_mock:
            r = client.post('/funding/profiles', json=dict(BASE, project_stage='post'))
        assert r.status_code == 201 and r.json() == {"id": 1, "confirmed": True}
        send_mock.assert_not_called()                       # no re-confirmation email
        _, kwargs = mock_db.funding_profiles.upsert_by_email.call_args
        assert kwargs['email_confirmed'] is True             # confirmation preserved on update
        assert kwargs['project_stage'] == 'post'             # inputs actually updated

    def test_returning_unconfirmed_still_sends_confirmation(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_profiles.get_by_email.return_value = ns(id=1, email_confirmed=False)
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=1)
        with patch.object(F, 'send_funding_confirmation_email') as send_mock:
            r = client.post('/funding/profiles', json=BASE)
        assert r.status_code == 201 and r.json()['confirmed'] is False
        send_mock.assert_called_once()


class TestConfirmLinkEncoding:
    def test_plus_alias_email_link_is_url_encoded(self, client, mock_db, ns):
        """A '+' in the email must be percent-encoded in the confirmation link, or it
        decodes to a space downstream and the confirm token 403s (Gmail +aliases)."""
        import routes.funding as F
        from unittest.mock import patch

        mock_db.funding_profiles.get_by_email.return_value = None  # fresh signup -> confirmation sent
        mock_db.funding_profiles.upsert_by_email.return_value = ns(id=42)
        captured = {}

        def fake_send(to_email, confirm_url):
            captured['to'] = to_email
            captured['url'] = confirm_url

        with patch.object(F, 'send_funding_confirmation_email', fake_send):
            r = client.post('/funding/profiles', json=dict(BASE, email='Maya+Film@Example.com'))

        assert r.status_code == 201
        assert captured['to'] == 'maya+film@example.com'          # stored/keyed raw+lowercased
        assert 'e=maya%2Bfilm%40example.com' in captured['url']    # '+'→%2B, '@'→%40 in the link
        assert '?e=maya+film' not in captured['url']               # no raw '+' left in the query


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


OPP_BASE = {"type": "grant", "name": "Test Fund", "url": "https://ex.org/fund"}


def _opp_ns(ns, **over):
    base = dict(
        id=5, type="grant", name="F", org=None, url=None, description=None,
        amount_cents=None, deadline_ts=0, recurring="annual", eligibility={},
        application_burden=None, prestige=None, themes=[], alumni_circuit=[],
        warm_path=None, source="scrape", verified_ts=0, status="needs_review", created_ts=1,
    )
    base.update(over)
    return ns(**base)


class TestFundingOpportunities:
    def test_list_requires_dashboard_password(self, client, mock_db):
        assert client.get("/funding/opportunities").status_code == 403

    def test_list_with_password_and_status_filter(self, client, mock_db, ns):
        mock_db.funding_opportunities.list_filtered.return_value = [_opp_ns(ns, name="Firelight")]
        r = client.get("/funding/opportunities?status=needs_review", headers=DASH)
        assert r.status_code == 200
        assert r.json()[0]["name"] == "Firelight"
        mock_db.funding_opportunities.list_filtered.assert_called_once_with("needs_review")

    def test_create_requires_password(self, client, mock_db):
        assert client.post("/funding/opportunities", json=OPP_BASE).status_code == 403

    def test_create_lands_needs_review(self, client, mock_db, ns):
        mock_db.funding_opportunities.create.return_value = ns(id=9)
        r = client.post("/funding/opportunities", json=OPP_BASE, headers=DASH)
        assert r.status_code == 201 and r.json()["id"] == 9
        _, kwargs = mock_db.funding_opportunities.create.call_args
        assert kwargs["status"] == "needs_review" and kwargs["verified_ts"] == 0

    def test_verify_stamps_verified_ts(self, client, mock_db, ns):
        mock_db.funding_opportunities.get_or_none.return_value = _opp_ns(ns)
        mock_db.funding_opportunities.update.return_value = _opp_ns(ns, status="active", verified_ts=123)
        r = client.put("/funding/opportunities/5", json={"status": "active"}, headers=DASH)
        assert r.status_code == 200
        _, kwargs = mock_db.funding_opportunities.update.call_args
        assert kwargs["status"] == "active" and kwargs["verified_ts"] > 0  # auto-stamped

    def test_update_attrs_only_does_not_stamp_verified(self, client, mock_db, ns):
        mock_db.funding_opportunities.get_or_none.return_value = _opp_ns(ns)
        mock_db.funding_opportunities.update.return_value = _opp_ns(ns, prestige=4)
        r = client.put("/funding/opportunities/5", json={"prestige": 4}, headers=DASH)
        assert r.status_code == 200
        _, kwargs = mock_db.funding_opportunities.update.call_args
        assert kwargs == {"prestige": 4}  # nothing else touched; verified_ts NOT set

    def test_update_nonexistent_404(self, client, mock_db):
        mock_db.funding_opportunities.get_or_none.return_value = None
        r = client.put("/funding/opportunities/999", json={"prestige": 3}, headers=DASH)
        assert r.status_code == 404

    def test_delete_requires_password_then_deletes(self, client, mock_db):
        assert client.delete("/funding/opportunities/5").status_code == 403
        r = client.delete("/funding/opportunities/5", headers=DASH)
        assert r.status_code == 200
        mock_db.funding_opportunities.delete.assert_called_once_with(5)


MATCH_IN = {
    "profile_id": 1, "opportunity_id": 5, "score": 0.88,
    "scores": {"s1_project_stage_precision": 1.0}, "breakdown": {"s1_project_stage_precision": 0.2},
    "rubric_version": "v001",
}


def _match_ns(ns, **over):
    base = dict(id=1, cycle="2026-07-15", profile_id=1, opportunity_id=5,
                filmmaker_name="Maya", filmmaker_email="maya@x.com",
                opportunity_name="Firelight", opportunity_type="grant",
                score=0.88, scores={}, breakdown={}, s5_justification=None,
                s5_model_scored=False, rubric_version="v001", flags=[], created_ts=1)
    base.update(over)
    return ns(**base)


class TestFundingMatches:
    def test_push_requires_password(self, client, mock_db):
        r = client.post("/funding/matches", json={"cycle": "2026-07-15", "matches": [MATCH_IN]})
        assert r.status_code == 403

    def test_push_upserts_batch_with_cycle_stamped(self, client, mock_db, ns):
        mock_db.funding_matches.upsert_batch.return_value = [ns(id=1), ns(id=2)]
        body = {"cycle": "2026-07-15", "matches": [MATCH_IN, dict(MATCH_IN, opportunity_id=6)]}
        r = client.post("/funding/matches", json=body, headers=DASH)
        assert r.status_code == 201 and r.json()["upserted"] == 2
        args, _ = mock_db.funding_matches.upsert_batch.call_args
        rows = args[0]
        assert len(rows) == 2 and all(row["cycle"] == "2026-07-15" for row in rows)

    def test_list_requires_password(self, client, mock_db):
        assert client.get("/funding/matches").status_code == 403

    def test_list_by_cycle(self, client, mock_db, ns):
        mock_db.funding_matches.list_by_cycle.return_value = [_match_ns(ns)]
        r = client.get("/funding/matches?cycle=2026-07-15", headers=DASH)
        assert r.status_code == 200 and r.json()[0]["profile_id"] == 1
        mock_db.funding_matches.list_by_cycle.assert_called_once_with("2026-07-15")

    def test_list_defaults_to_latest_cycle(self, client, mock_db, ns):
        mock_db.funding_matches.latest_cycle.return_value = "2026-08-01"
        mock_db.funding_matches.list_by_cycle.return_value = []
        r = client.get("/funding/matches", headers=DASH)
        assert r.status_code == 200
        mock_db.funding_matches.list_by_cycle.assert_called_once_with("2026-08-01")

    def test_list_no_cycles_returns_empty(self, client, mock_db):
        mock_db.funding_matches.latest_cycle.return_value = None
        r = client.get("/funding/matches", headers=DASH)
        assert r.status_code == 200 and r.json() == []


def _corr_ns(ns, **over):
    base = dict(id=1, cycle="2026-07-15", match_id=1, profile_id=1, opportunity_id=5,
                action="approve", reason_code=None, note=None, score=0.88, scores={},
                breakdown={}, rubric_version="v001", created_ts=1)
    base.update(over)
    return ns(**base)


class TestFundingCorrections:
    def test_create_requires_password(self, client, mock_db):
        r = client.post("/funding/corrections", json={"profile_id": 1, "opportunity_id": 5, "action": "approve"})
        assert r.status_code == 403

    def test_create_appends(self, client, mock_db, ns):
        mock_db.funding_corrections.create.return_value = ns(id=9)
        body = {"profile_id": 1, "opportunity_id": 5, "action": "reject",
                "reason_code": "theme_miss", "cycle": "2026-07-15"}
        r = client.post("/funding/corrections", json=body, headers=DASH)
        assert r.status_code == 201 and r.json()["id"] == 9
        _, kwargs = mock_db.funding_corrections.create.call_args
        assert kwargs["action"] == "reject" and kwargs["reason_code"] == "theme_miss"

    def test_invalid_action_rejected_400(self, client, mock_db):
        r = client.post("/funding/corrections",
                        json={"profile_id": 1, "opportunity_id": 5, "action": "maybe"}, headers=DASH)
        assert r.status_code == 400
        mock_db.funding_corrections.create.assert_not_called()

    def test_list_requires_password_then_returns(self, client, mock_db, ns):
        assert client.get("/funding/corrections").status_code == 403
        mock_db.funding_corrections.list_since.return_value = [_corr_ns(ns)]
        r = client.get("/funding/corrections?since_ts=100", headers=DASH)
        assert r.status_code == 200 and r.json()[0]["action"] == "approve"
        mock_db.funding_corrections.list_since.assert_called_once_with(since_ts=100)


# ---------------------------------------------------------------------------
# Drafts + send (delivery)
# ---------------------------------------------------------------------------


def _draft_ns(ns, **over):
    base = dict(id=1, cycle="2026-07-15", profile_id=1, email="a@x.com", filmmaker_name="Ada",
                subject="s", html="<html></html>", opportunity_ids=[5], status="draft",
                provider_id=None, error=None, sent_ts=None, created_ts=1)
    base.update(over)
    return ns(**base)


def _profile_ns(ns, **over):
    base = dict(id=1, email="a@x.com", name="Ada", status="active", email_confirmed=True)
    base.update(over)
    return ns(**base)


class TestFundingDraftsBuild:
    def test_build_requires_password(self, client, mock_db):
        assert client.post("/funding/drafts/build?cycle=2026-07-15").status_code == 403

    def test_build_groups_approved_orders_and_skips_rejected(self, client, mock_db, ns):
        # opp5 approve, opp6 reject (excluded), opp7 boost, opp8 pin — latest action wins.
        corr = [
            _corr_ns(ns, profile_id=1, opportunity_id=5, action="approve", score=0.9),
            _corr_ns(ns, profile_id=1, opportunity_id=6, action="reject", score=0.5),
            _corr_ns(ns, profile_id=1, opportunity_id=7, action="boost", score=0.7),
            _corr_ns(ns, profile_id=1, opportunity_id=8, action="pin", score=0.6),
        ]
        mock_db.funding_corrections.list_by_cycle.return_value = corr
        mock_db.funding_drafts.list_by_cycle.return_value = []            # nothing sent yet
        mock_db.funding_profiles.get.return_value = _profile_ns(ns)
        opp_by_id = {oid: _opp_ns(ns, id=oid, name=f"Opp{oid}", url="https://e/x") for oid in (5, 7, 8)}
        mock_db.funding_opportunities.get_or_none.side_effect = lambda oid: opp_by_id.get(oid)

        r = client.post("/funding/drafts/build?cycle=2026-07-15", headers=DASH)
        assert r.status_code == 200
        data = r.json()
        assert data["built"] == 1 and data["total_opportunities"] == 3   # opp6 reject excluded
        _, kwargs = mock_db.funding_drafts.upsert_issue.call_args
        assert kwargs["opportunity_ids"] == [8, 7, 5]                     # pin, boost, approve
        assert kwargs["status"] == "draft"

    def test_build_skips_already_sent_issue(self, client, mock_db, ns):
        mock_db.funding_corrections.list_by_cycle.return_value = [
            _corr_ns(ns, profile_id=1, opportunity_id=5, action="approve")
        ]
        mock_db.funding_drafts.list_by_cycle.return_value = [_draft_ns(ns, profile_id=1, status="sent")]
        mock_db.funding_profiles.get.return_value = _profile_ns(ns)
        mock_db.funding_opportunities.get_or_none.return_value = _opp_ns(ns, id=5)
        r = client.post("/funding/drafts/build?cycle=2026-07-15", headers=DASH)
        assert r.status_code == 200 and r.json()["built"] == 0
        mock_db.funding_drafts.upsert_issue.assert_not_called()

    def test_build_skips_unsubscribed_profile(self, client, mock_db, ns):
        mock_db.funding_corrections.list_by_cycle.return_value = [
            _corr_ns(ns, profile_id=1, opportunity_id=5, action="approve")
        ]
        mock_db.funding_drafts.list_by_cycle.return_value = []
        mock_db.funding_profiles.get.return_value = _profile_ns(ns, status="unsubscribed")
        mock_db.funding_opportunities.get_or_none.return_value = _opp_ns(ns, id=5)
        r = client.post("/funding/drafts/build?cycle=2026-07-15", headers=DASH)
        assert r.json()["built"] == 0
        mock_db.funding_drafts.upsert_issue.assert_not_called()


class TestFundingDraftsList:
    def test_list_requires_password(self, client, mock_db):
        assert client.get("/funding/drafts?cycle=2026-07-15").status_code == 403

    def test_list_returns_drafts(self, client, mock_db, ns):
        mock_db.funding_drafts.list_by_cycle.return_value = [_draft_ns(ns, subject="hello")]
        r = client.get("/funding/drafts?cycle=2026-07-15", headers=DASH)
        assert r.status_code == 200 and r.json()[0]["subject"] == "hello"


class TestFundingDraftsSend:
    def test_send_requires_password(self, client, mock_db):
        assert client.post("/funding/drafts/send", json={"cycle": "2026-07-15"}).status_code == 403

    def test_dry_run_is_default_and_sends_nothing(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_drafts.list_sendable.return_value = [_draft_ns(ns)]
        mock_db.funding_profiles.get.return_value = _profile_ns(ns)
        with patch.object(F, "send_funding_issue_email") as send_mock, \
             patch.object(F, "post_to_slack") as slack_mock:
            r = client.post("/funding/drafts/send", json={"cycle": "2026-07-15"}, headers=DASH)
        assert r.status_code == 200
        data = r.json()
        assert data["dry_run"] is True and data["sent"] == 1
        assert data["issues"][0]["status"] == "would_send"
        send_mock.assert_not_called()
        slack_mock.assert_not_called()
        mock_db.funding_drafts.mark.assert_not_called()

    def test_real_send_marks_sent_and_alerts(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_drafts.list_sendable.return_value = [_draft_ns(ns)]
        mock_db.funding_profiles.get.return_value = _profile_ns(ns)
        with patch.object(F, "send_funding_issue_email", return_value="resend-123") as send_mock, \
             patch.object(F, "post_to_slack") as slack_mock:
            r = client.post("/funding/drafts/send",
                            json={"cycle": "2026-07-15", "dry_run": False}, headers=DASH)
        data = r.json()
        assert data["dry_run"] is False and data["sent"] == 1 and data["failed"] == 0
        send_mock.assert_called_once()
        _, kwargs = mock_db.funding_drafts.mark.call_args
        assert kwargs["status"] == "sent" and kwargs["provider_id"] == "resend-123"
        slack_mock.assert_called_once()

    def test_send_skips_unconfirmed(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_drafts.list_sendable.return_value = [_draft_ns(ns)]
        mock_db.funding_profiles.get.return_value = _profile_ns(ns, email_confirmed=False)
        with patch.object(F, "send_funding_issue_email") as send_mock, \
             patch.object(F, "post_to_slack"):
            r = client.post("/funding/drafts/send",
                            json={"cycle": "2026-07-15", "dry_run": False}, headers=DASH)
        data = r.json()
        assert data["skipped"] == 1 and data["sent"] == 0
        send_mock.assert_not_called()
        _, kwargs = mock_db.funding_drafts.mark.call_args
        assert kwargs["status"] == "skipped"

    def test_send_failure_marks_failed(self, client, mock_db, ns):
        import routes.funding as F
        from unittest.mock import patch
        mock_db.funding_drafts.list_sendable.return_value = [_draft_ns(ns)]
        mock_db.funding_profiles.get.return_value = _profile_ns(ns)
        with patch.object(F, "send_funding_issue_email", side_effect=RuntimeError("resend down")), \
             patch.object(F, "post_to_slack"):
            r = client.post("/funding/drafts/send",
                            json={"cycle": "2026-07-15", "dry_run": False}, headers=DASH)
        data = r.json()
        assert data["failed"] == 1 and data["sent"] == 0
        _, kwargs = mock_db.funding_drafts.mark.call_args
        assert kwargs["status"] == "failed" and "resend down" in kwargs["error"]


class TestFundingSentPairs:
    def test_requires_password(self, client, mock_db):
        assert client.get("/funding/sent-pairs").status_code == 403

    def test_expands_opportunity_ids(self, client, mock_db, ns):
        mock_db.funding_drafts.list_sent.return_value = [
            _draft_ns(ns, profile_id=1, opportunity_ids=[5, 7]),
            _draft_ns(ns, profile_id=2, opportunity_ids=[9]),
        ]
        r = client.get("/funding/sent-pairs", headers=DASH)
        assert r.status_code == 200
        pairs = r.json()
        assert {"profile_id": 1, "opportunity_id": 5} in pairs
        assert {"profile_id": 1, "opportunity_id": 7} in pairs
        assert {"profile_id": 2, "opportunity_id": 9} in pairs
        assert len(pairs) == 3


# ---------------------------------------------------------------------------
# Runway signal (advisory)
# ---------------------------------------------------------------------------


class TestRunwaySignal:
    def test_category_buckets(self):
        from utils.runway import runway_category
        NOW, DAY = 1_760_000_000, 86400
        assert runway_category(NOW + 40 * DAY, 5, "annual", NOW) == "tight"     # 40 < 50
        assert runway_category(NOW + 60 * DAY, 5, "annual", NOW) == "moderate"  # 50 <= 60 < 100
        assert runway_category(NOW + 120 * DAY, 5, "annual", NOW) == "ample"    # >= 100
        assert runway_category(0, 3, "rolling", NOW) == "rolling"
        assert runway_category(NOW - DAY, 3, "annual", NOW) == "expired"
        assert runway_category(0, 3, "annual", NOW) is None                     # non-rolling, no deadline

    def test_email_shows_runway_badge(self):
        from utils.funding_render import render_issue
        NOW, DAY = 1_760_000_000, 86400
        opp = {"name": "Tight Fund", "type": "grant", "url": "https://e/x",
               "deadline_ts": NOW + 10 * DAY, "recurring": "annual", "application_burden": 3}
        _, html = render_issue({"name": "Ada", "email": "a@x.com"}, [opp], now=NOW)
        assert "Tight timeline" in html   # 10 days left, wants 30 -> tight badge rendered

    def test_email_no_badge_when_now_zero(self):
        from utils.funding_render import render_issue
        opp = {"name": "Fund", "type": "grant", "url": "https://e/x",
               "deadline_ts": 1_760_000_000, "recurring": "annual", "application_burden": 3}
        _, html = render_issue({"name": "Ada", "email": "a@x.com"}, [opp], now=0)
        assert not any(lbl in html for lbl in ("Tight timeline", "Plan ahead", "Ample runway"))
