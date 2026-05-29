"""Analytics routes: event ingestion and dashboard metrics.

Ingestion endpoints (POST /analytics/events and POST /analytics/errors) require no auth —
they are fire-and-forget and should never block the user experience.

Dashboard endpoints (GET /analytics/dashboard/*) require the X-Dashboard-Password header
to match the DASHBOARD_PASSWORD environment variable.
"""

import os
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import (
    TrackEventBody,
    TrackErrorBody,
    UserMetricsResponse,
    SystemMetricsResponse,
    RevenueMetricsResponse,
    FunnelMetricsResponse,
    RecentError,
)

router = APIRouter(tags=["analytics"])

_SECONDS_IN_DAY = 86_400
_SECONDS_IN_MONTH = 30 * _SECONDS_IN_DAY


# ---------------------------------------------------------------------------
# Auth helper
# ---------------------------------------------------------------------------


def _verify_dashboard_password(request: Request):
    """Returns True if the request carries the correct dashboard password, else False."""
    expected = os.getenv("DASHBOARD_PASSWORD", "")
    if not expected:
        return False
    provided = request.headers.get("X-Dashboard-Password", "")
    return provided == expected


# ---------------------------------------------------------------------------
# Ingestion — no auth, fire-and-forget
# ---------------------------------------------------------------------------


@router.post("/analytics/events", status_code=201)
def track_event(body: TrackEventBody):
    """Ingest a client-side behavioral event. Never returns an error to the caller."""
    try:
        db.analytics_events.log_event(
            event_type=body.event_type,
            user_id=body.user_id,
            session_id=body.session_id,
            properties=body.properties,
        )
    except Exception:
        pass  # Swallow silently — never disrupt the user experience
    return {"ok": True}


@router.post("/analytics/errors", status_code=201)
def track_error(body: TrackErrorBody):
    """Ingest a client-side or server-side error. Never returns an error to the caller."""
    try:
        db.analytics_errors.log_error(
            error_type=body.error_type,
            error_message=body.error_message,
            stack_trace=body.stack_trace,
            endpoint=body.endpoint,
            user_id=body.user_id,
            properties=body.properties,
        )
    except Exception:
        pass
    return {"ok": True}


# ---------------------------------------------------------------------------
# Dashboard — password-protected
# ---------------------------------------------------------------------------


@router.get("/analytics/dashboard/users", response_model=UserMetricsResponse)
def get_user_metrics(request: Request):
    """DAU, WAU, MAU, retention cohorts. Requires X-Dashboard-Password header."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    now = int(time.time())
    day_ago = now - _SECONDS_IN_DAY
    week_ago = now - (7 * _SECONDS_IN_DAY)
    month_ago = now - _SECONDS_IN_MONTH
    two_months_ago = now - (2 * _SECONDS_IN_MONTH)

    dau = db.analytics_events.count_unique_users(day_ago)
    wau = db.analytics_events.count_unique_users(week_ago)
    mau = db.analytics_events.count_unique_users(month_ago)
    total_users = db.analytics_events.count_total_users()

    # Month-over-month user growth
    mau_prev = db.analytics_events.count_unique_users(two_months_ago) - mau
    if mau_prev > 0:
        monthly_growth_pct = round(((mau - mau_prev) / mau_prev) * 100, 1)
    else:
        monthly_growth_pct = None

    d1 = db.analytics_events.get_retention_pct(1)
    d7 = db.analytics_events.get_retention_pct(7)
    d30 = db.analytics_events.get_retention_pct(30)
    m1 = db.analytics_events.get_monthly_retention_pct()

    return UserMetricsResponse(
        dau=dau,
        wau=wau,
        mau=mau,
        total_users=total_users,
        monthly_growth_pct=monthly_growth_pct,
        d1_retention_pct=d1,
        d7_retention_pct=d7,
        d30_retention_pct=d30,
        m1_retention_pct=m1,
    )


@router.get("/analytics/dashboard/system", response_model=SystemMetricsResponse)
def get_system_metrics(request: Request):
    """Error rates and recent errors. Requires X-Dashboard-Password header."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    now = int(time.time())
    day_ago = now - _SECONDS_IN_DAY
    week_ago = now - (7 * _SECONDS_IN_DAY)

    total_events_24h = db.analytics_events.count_events(day_ago)
    total_errors_24h = db.analytics_errors.count_errors(day_ago)
    total_errors_7d = db.analytics_errors.count_errors(week_ago)

    if total_events_24h > 0:
        error_rate_pct = round((total_errors_24h / total_events_24h) * 100, 2)
    else:
        error_rate_pct = 0.0

    recent_raw = db.analytics_errors.list_recent(20)
    recent_errors = [
        RecentError(
            id=e.id,
            error_type=e.error_type,
            error_message=e.error_message,
            endpoint=getattr(e, "endpoint", None),
            created_ts=e.created_ts,
        )
        for e in recent_raw
    ]

    return SystemMetricsResponse(
        total_events_24h=total_events_24h,
        total_errors_24h=total_errors_24h,
        total_errors_7d=total_errors_7d,
        error_rate_pct=error_rate_pct,
        recent_errors=recent_errors,
    )


@router.get("/analytics/dashboard/revenue", response_model=RevenueMetricsResponse)
def get_revenue_metrics(request: Request):
    """Revenue metrics derived from the transactions table. Requires X-Dashboard-Password header."""
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    now = int(time.time())
    month_ago = now - _SECONDS_IN_MONTH
    two_months_ago = now - (2 * _SECONDS_IN_MONTH)

    # Fetch all transactions
    all_txns = db.transactions.list_all()

    total_revenue_cents = sum(getattr(t, "price", 0) or 0 for t in all_txns)
    total_transactions = len(all_txns)
    unique_customers = len({getattr(t, "customer_id", None) for t in all_txns if getattr(t, "customer_id", None)})

    avg_contract_value_cents = (
        total_revenue_cents // unique_customers if unique_customers > 0 else 0
    )

    # Current month revenue (last 30 days)
    current_month_txns = [t for t in all_txns if getattr(t, "created_ts", 0) >= month_ago]
    current_month_revenue = sum(getattr(t, "price", 0) or 0 for t in current_month_txns)

    # Previous month revenue (30-60 days ago)
    prev_month_txns = [
        t for t in all_txns
        if two_months_ago <= getattr(t, "created_ts", 0) < month_ago
    ]
    prev_month_revenue = sum(getattr(t, "price", 0) or 0 for t in prev_month_txns)

    # MRR = current month revenue; ARR = MRR * 12
    mrr_cents = current_month_revenue
    arr_cents = mrr_cents * 12

    if prev_month_revenue > 0:
        monthly_growth_pct = round(((current_month_revenue - prev_month_revenue) / prev_month_revenue) * 100, 1)
    else:
        monthly_growth_pct = None

    return RevenueMetricsResponse(
        total_revenue_cents=total_revenue_cents,
        total_transactions=total_transactions,
        total_customers=unique_customers,
        avg_contract_value_cents=avg_contract_value_cents,
        mrr_cents=mrr_cents,
        arr_cents=arr_cents,
        current_month_revenue_cents=current_month_revenue,
        prev_month_revenue_cents=prev_month_revenue,
        monthly_growth_pct=monthly_growth_pct,
    )


# Event types the funnel dashboard surfaces. Adding a new one? Also add a field
# to FunnelMetricsResponse in app/schemas.py and to the funnel tab on the frontend.
_FUNNEL_EVENT_TYPES = [
    "signup_started",
    "signup_completed",
    "series_created",
    "episode_upload_started",
    "episode_upload_succeeded",
    "episode_published",
    "series_page_viewed",
    "episode_page_viewed",
    "episode_stream_started",
    "fundraise_progress_viewed",
    "checkout_started",
    "checkout_redirected",
    "payment_completed",
]


@router.get("/analytics/dashboard/funnels", response_model=FunnelMetricsResponse)
def get_funnel_metrics(request: Request, window_seconds: int = _SECONDS_IN_DAY):
    """Per-event counts over a rolling window (default 24h).

    Used by the dashboard to show signup→activation, upload→publish, and
    checkout→payment funnels. Counts come from analytics_events.event_type;
    no joins required.
    """
    if not _verify_dashboard_password(request):
        return JSONResponse({"error": "Unauthorized"}, status_code=403)

    # Sanity-clamp the window so a typo'd query string can't ask for years
    # of data and DOS the dashboard query.
    window_seconds = max(60, min(window_seconds, 90 * _SECONDS_IN_DAY))
    now = int(time.time())
    window_start = now - window_seconds

    counts = {
        event_type: db.analytics_events.count_events(window_start, event_type)
        for event_type in _FUNNEL_EVENT_TYPES
    }

    return FunnelMetricsResponse(
        window_start_ts=window_start,
        window_seconds=window_seconds,
        **counts,
    )
