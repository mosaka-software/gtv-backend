"""Root conftest — sets dummy env vars and mocks external services before app import."""

import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

# --- Env vars must be set BEFORE any app code is imported ---
os.environ.setdefault("SUPABASE_PROJECT_ID", "test-project")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
os.environ.setdefault("BUNNY_API_KEY", "test-bunny-key")
os.environ.setdefault("BUNNY_LIBRARY_ID", "12345")
os.environ.setdefault("BUNNY_PULL_ZONE", "test-zone")
os.environ.setdefault("BUNNY_TOKEN_AUTH_KEY", "test-token-key")
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_fake")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_test")
os.environ.setdefault("STRIPE_CONNECT_WEBHOOK_SECRET", "whsec_connect_test")

# --- Mock external packages that may not be installed locally ---
# supabase: used by database/db.py and utils/jwt_auth.py
_mock_supabase = MagicMock()
sys.modules.setdefault("supabase", _mock_supabase)

# stripe: used by routes/stripe.py
if "stripe" not in sys.modules:
    _mock_stripe = MagicMock()
    _mock_stripe.error = type("error", (), {
        "StripeError": type("StripeError", (Exception,), {}),
        "SignatureVerificationError": type("SignatureVerificationError", (Exception,), {}),
    })()
    sys.modules["stripe"] = _mock_stripe

import pytest
from fastapi.testclient import TestClient

from app.main import app
from utils.jwt_auth import get_current_user

TEST_USER_ID = "00000000-0000-0000-0000-000000000001"


def _ns(**kwargs) -> SimpleNamespace:
    """Shorthand for creating SimpleNamespace test objects."""
    return SimpleNamespace(**kwargs)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def mock_db():
    """Provide a fresh MagicMock for `db` and patch it into all route modules."""
    db = MagicMock()
    with (
        patch("routes.profiles.db", db),
        patch("routes.series.db", db),
        patch("routes.series_display.db", db),
        patch("routes.episodes.db", db),
        patch("routes.events.db", db),
        patch("routes.videos.db", db),
        patch("routes.stripe.db", db),
        patch("routes.funding.db", db),
    ):
        yield db


@pytest.fixture()
def mock_bunny():
    """Provide a fresh MagicMock for `bunny` and patch it into route modules."""
    bunny = MagicMock()
    with (
        patch("routes.episodes.bunny", bunny),
        patch("routes.videos.bunny", bunny),
    ):
        yield bunny


@pytest.fixture()
def client(mock_db):
    """TestClient with mocked DB (no auth override — endpoints without auth work)."""
    return TestClient(app)


@pytest.fixture()
def auth_client(mock_db):
    """TestClient with mocked DB AND authenticated user."""
    app.dependency_overrides[get_current_user] = lambda: TEST_USER_ID
    yield TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture()
def ns():
    """Expose the _ns helper to tests."""
    return _ns
