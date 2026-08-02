"""Pydantic request/response models for all API endpoints.

Keeps route files focused on logic by centralising validation and serialisation here.
DB column types come from database/migrations/001_initial_schema.sql and 002_fundraise_seasons.sql.
"""

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


class ProfileResponse(BaseModel):
    user_id: str
    username: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    social_links: dict = {}
    profile_sections: list = [
        {"type": "bio", "visible": True},
        {"type": "links", "visible": True},
        {"type": "work", "visible": True},
    ]


class PublicSeriesItem(BaseModel):
    id: int
    title: str
    slug: Optional[str] = None
    description: str
    template: Optional[str] = None
    cover_url: Optional[str] = None
    status: str


class PublicProfileResponse(BaseModel):
    username: str
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    social_links: dict = {}
    profile_sections: list = []
    series: list[PublicSeriesItem] = []


class UpdateProfileBody(BaseModel):
    username: Optional[str] = None
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    social_links: Optional[dict] = None
    profile_sections: Optional[list] = None


# ---------------------------------------------------------------------------
# Series
# ---------------------------------------------------------------------------


class CreateSeriesBody(BaseModel):
    title: str
    description: str = ""
    slug: str
    status: str = "active"
    cover_url: Optional[str] = None


class UpdateSeriesBody(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    seasons: Optional[str] = None
    fundraise_baseline: Optional[int] = None
    slug: Optional[str] = None
    status: Optional[str] = None


class SeriesResponse(BaseModel):
    id: int
    owner_id: str
    title: str
    description: str
    slug: Optional[str] = None
    seasons: Optional[str] = None
    fundraise_baseline: Optional[int] = None
    status: str = "active"
    created_ts: int


# ---------------------------------------------------------------------------
# Episodes
# ---------------------------------------------------------------------------


class Currency(str, Enum):
    USD = "usd"
    EUR = "eur"
    GBP = "gbp"
    CAD = "cad"
    AUD = "aud"
    JPY = "jpy"

    @classmethod
    def is_valid(cls, value: str) -> bool:
        return value in cls._value2member_map_


class CreateEpisodeBody(BaseModel):
    series_id: int
    title: str
    description: str
    bunny_id: str
    rank: int = 0
    price: Optional[int] = None
    currency: str = "usd"
    release_type: str = "immediate"
    release_params: dict = {}
    season: Optional[str] = None
    hidden: bool = False
    status: str = "active"


class UpdateEpisodeBody(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    rank: Optional[int] = None
    price: Optional[float] = None
    currency: Optional[str] = None
    release_type: Optional[str] = None
    release_kwargs: Optional[str] = None
    season: Optional[str] = None
    hidden: Optional[bool] = None
    status: Optional[str] = None


class EpisodeResponse(BaseModel):
    id: int
    series_id: int
    title: str
    description: str
    rank: Optional[int] = None
    price: Optional[float] = None
    currency: Optional[str] = None
    season: Optional[str] = None
    hidden: bool = False
    status: str = "active"
    release_type: Optional[str] = None
    release_kwargs: Optional[str] = None
    released: bool = False
    released_ts: Optional[int] = None
    created_ts: int


class EpisodeListItem(EpisodeResponse):
    """Extended episode with computed fundraise fields and access info."""

    fundraise_start: Optional[int] = None
    fundraise_end: Optional[int] = None
    fundraise_progress: Optional[float] = None
    # Cents raised toward this episode's fundraise chunk. Clamped to [0, fundraise_amount].
    fundraise_raised: Optional[int] = None
    has_access: Optional[bool] = None


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


class CreateEventBody(BaseModel):
    series_id: int
    title: str
    description: str = ""
    venue_name: str
    venue_address: str = ""
    start_ts: int
    end_ts: int
    capacity: Optional[int] = None
    price: int = 0
    currency: str = "usd"


class UpdateEventBody(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    venue_name: Optional[str] = None
    venue_address: Optional[str] = None
    start_ts: Optional[int] = None
    end_ts: Optional[int] = None
    capacity: Optional[int] = None
    price: Optional[int] = None
    currency: Optional[str] = None
    status: Optional[str] = None


class EventResponse(BaseModel):
    id: int
    series_id: int
    creator_id: str
    title: str
    description: Optional[str] = None
    venue_name: str
    venue_address: Optional[str] = None
    start_ts: int
    end_ts: int
    capacity: Optional[int] = None
    price: int = 0
    currency: str = "usd"
    status: str = "active"
    tickets_sold: int = 0
    created_ts: int


class EventRegistrationResponse(BaseModel):
    id: int
    event_id: int
    user_id: str
    ticket_id: str
    price_paid: int
    currency: str = "usd"
    status: str = "active"
    created_ts: int


class MyTicketResponse(BaseModel):
    id: int
    event_id: int
    ticket_id: str
    price_paid: int
    currency: str = "usd"
    status: str = "active"
    created_ts: int
    event_title: str
    event_venue_name: str
    event_venue_address: Optional[str] = None
    event_start_ts: int
    event_status: str = "active"
    series_title: str
    series_slug: Optional[str] = None


# ---------------------------------------------------------------------------
# Series Display
# ---------------------------------------------------------------------------


class SeriesDisplayResponse(BaseModel):
    series_id: int
    cover_url: Optional[str] = None
    template: Optional[str] = None
    page_config: Optional[dict] = None


class UpdateSeriesDisplayBody(BaseModel):
    cover_url: Optional[str] = None
    template: Optional[str] = None
    page_config: Optional[dict] = None


# ---------------------------------------------------------------------------
# Videos
# ---------------------------------------------------------------------------


class VideoUploadResponse(BaseModel):
    videoId: str
    libraryId: str
    signature: str
    expirationTime: str


# ---------------------------------------------------------------------------
# Stripe
# ---------------------------------------------------------------------------


class CheckoutSessionResponse(BaseModel):
    checkout_url: str
    session_id: str


class ConnectOnboardingResponse(BaseModel):
    onboarding_url: str
    stripe_account_id: Optional[str] = None


class ConnectRefreshResponse(BaseModel):
    onboarding_url: str


class StripeCapabilities(BaseModel):
    card_payments: str = "inactive"
    transfers: str = "inactive"


class ConnectStatusResponse(BaseModel):
    connected: bool
    stripe_account_id: Optional[str] = None
    onboarding_complete: bool
    charges_enabled: bool
    capabilities: StripeCapabilities
    pending_requirements: list[str] = []
    errors: list[Any] = []


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


class TrackEventBody(BaseModel):
    event_type: str
    user_id: Optional[str] = None
    session_id: Optional[str] = None
    properties: dict = {}


class TrackErrorBody(BaseModel):
    error_type: str
    error_message: str
    stack_trace: Optional[str] = None
    endpoint: Optional[str] = None
    user_id: Optional[str] = None
    properties: dict = {}


class RecentError(BaseModel):
    id: int
    error_type: str
    error_message: str
    endpoint: Optional[str] = None
    created_ts: int


class UserMetricsResponse(BaseModel):
    dau: int
    wau: int
    mau: int
    total_users: int
    monthly_growth_pct: Optional[float] = None
    d1_retention_pct: Optional[float] = None
    d7_retention_pct: Optional[float] = None
    d30_retention_pct: Optional[float] = None
    m1_retention_pct: Optional[float] = None


class SystemMetricsResponse(BaseModel):
    total_events_24h: int
    total_errors_24h: int
    total_errors_7d: int
    error_rate_pct: float
    recent_errors: list[RecentError] = []


class RevenueMetricsResponse(BaseModel):
    total_revenue_cents: int
    total_transactions: int
    total_customers: int
    avg_contract_value_cents: int
    mrr_cents: int
    arr_cents: int
    current_month_revenue_cents: int
    prev_month_revenue_cents: int
    monthly_growth_pct: Optional[float] = None


class FunnelMetricsResponse(BaseModel):
    """Named-event funnel counts over a rolling window.

    Each field is a raw count of analytics_events rows where event_type matches
    the field name, since `window_start_ts`. Frontend computes conversion %s
    by dividing adjacent fields. Adding a new event to track? Add a field here
    AND to /analytics/dashboard/funnels in routes/analytics.py.
    """

    window_start_ts: int
    window_seconds: int

    # Signup
    signup_started: int = 0
    signup_completed: int = 0

    # Maker
    series_created: int = 0
    episode_upload_started: int = 0
    episode_upload_succeeded: int = 0
    episode_published: int = 0

    # Viewer
    series_page_viewed: int = 0
    episode_page_viewed: int = 0
    episode_stream_started: int = 0
    fundraise_progress_viewed: int = 0

    # Purchase
    checkout_started: int = 0
    checkout_redirected: int = 0
    payment_completed: int = 0


# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------


class StreamUrlResponse(BaseModel):
    url: str


class HealthResponse(BaseModel):
    status: str


# ---------------------------------------------------------------------------
# Whitelist / Waitlist
# ---------------------------------------------------------------------------


class WhitelistCheckResponse(BaseModel):
    whitelisted: bool


class WhitelistEntryResponse(BaseModel):
    id: int
    email: str
    user_id: Optional[str] = None
    created_ts: int


class AddToWhitelistBody(BaseModel):
    email: str


class WaitlistEntryResponse(BaseModel):
    id: int
    email: str
    created_ts: int
    variant: str | None = None


class JoinWaitlistBody(BaseModel):
    email: str
    variant: str | None = None


# ---------------------------------------------------------------------------
# Funding newsletter (Sow Fund Radar)
# ---------------------------------------------------------------------------


class FundingProfileCreate(BaseModel):
    # Required
    name: str
    email: str
    location_country: str
    career_stage: str            # student|emerging|mid|established
    project_logline: str
    project_stage: str           # development|preproduction|production|post|distribution
    # Optional / defaulted (survey fields; money as {min,max} integer cents)
    location_city: Optional[str] = None
    location_region: Optional[str] = None
    formats: list = []
    genres: list = []
    past_work_links: list = []
    track_record: Optional[str] = None
    budget_range_cents: Optional[dict] = None
    seeking_cents: Optional[dict] = None
    funding_use: list = []
    fiscal_sponsor: str = "no"   # yes|no|unsure
    communities_themes: Optional[str] = None
    favorite_brands: Optional[str] = None
    demographics: list = []      # consent-gated; dropped unless consent_demographics
    can_travel: Optional[bool] = None
    notes: Optional[str] = None
    consent_demographics: bool = False


class FundingProfileResponse(BaseModel):
    id: int
    email: str
    name: str
    user_id: Optional[str] = None
    location_city: Optional[str] = None
    location_region: Optional[str] = None
    location_country: Optional[str] = None
    career_stage: Optional[str] = None
    formats: list = []
    genres: list = []
    past_work_links: list = []
    track_record: Optional[str] = None
    project_logline: Optional[str] = None
    project_stage: Optional[str] = None
    budget_range_cents: Optional[dict] = None
    seeking_cents: Optional[dict] = None
    funding_use: list = []
    fiscal_sponsor: Optional[str] = None
    communities_themes: Optional[str] = None
    favorite_brands: Optional[str] = None
    demographics: Optional[list] = None
    can_travel: Optional[bool] = None
    notes: Optional[str] = None
    consent_demographics: bool = False
    email_confirmed: bool = False
    status: str = "active"
    created_ts: int


class FundingOpportunityCreate(BaseModel):
    type: str
    name: str
    org: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    amount_cents: Optional[dict] = None
    deadline_ts: int = 0
    recurring: str = "annual"
    eligibility: dict = {}
    application_burden: Optional[int] = None
    prestige: Optional[int] = None
    themes: list = []
    alumni_circuit: list = []
    warm_path: Optional[str] = None
    source: str = "scrape"


class FundingOpportunityUpdate(BaseModel):
    type: Optional[str] = None
    name: Optional[str] = None
    org: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    amount_cents: Optional[dict] = None
    deadline_ts: Optional[int] = None
    recurring: Optional[str] = None
    eligibility: Optional[dict] = None
    application_burden: Optional[int] = None
    prestige: Optional[int] = None
    themes: Optional[list] = None
    alumni_circuit: Optional[list] = None
    warm_path: Optional[str] = None
    source: Optional[str] = None
    status: Optional[str] = None            # needs_review|active|expired
    verified_ts: Optional[int] = None       # set automatically when status→active if omitted


class FundingOpportunityResponse(BaseModel):
    id: int
    type: str
    name: str
    org: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    amount_cents: Optional[dict] = None
    deadline_ts: int = 0
    recurring: str = "annual"
    eligibility: dict = {}
    application_burden: Optional[int] = None
    prestige: Optional[int] = None
    themes: list = []
    alumni_circuit: list = []
    warm_path: Optional[str] = None
    source: str = "scrape"
    verified_ts: int = 0
    status: str = "needs_review"
    created_ts: int


# ---------------------------------------------------------------------------
# Funding matches + corrections (learning loop)
# ---------------------------------------------------------------------------


class FundingMatchIn(BaseModel):
    profile_id: int
    opportunity_id: int
    filmmaker_name: Optional[str] = None
    filmmaker_email: Optional[str] = None
    opportunity_name: Optional[str] = None
    opportunity_type: Optional[str] = None
    score: float = 0.0
    scores: dict = {}
    breakdown: dict = {}
    s5_justification: Optional[str] = None
    s5_model_scored: bool = False
    rubric_version: Optional[str] = None
    flags: list = []


class FundingMatchesBatch(BaseModel):
    cycle: str
    matches: list[FundingMatchIn]


class FundingMatchResponse(BaseModel):
    id: int
    cycle: str
    profile_id: int
    opportunity_id: int
    filmmaker_name: Optional[str] = None
    filmmaker_email: Optional[str] = None
    opportunity_name: Optional[str] = None
    opportunity_type: Optional[str] = None
    score: float = 0.0
    scores: dict = {}
    breakdown: dict = {}
    s5_justification: Optional[str] = None
    s5_model_scored: bool = False
    rubric_version: Optional[str] = None
    flags: list = []
    created_ts: int


class FundingCorrectionCreate(BaseModel):
    profile_id: int
    opportunity_id: int
    action: str                                  # approve|reject|boost|pin
    cycle: Optional[str] = None
    match_id: Optional[int] = None
    reason_code: Optional[str] = None
    note: Optional[str] = None
    score: Optional[float] = None
    scores: Optional[dict] = None
    breakdown: Optional[dict] = None
    rubric_version: Optional[str] = None


class FundingCorrectionResponse(BaseModel):
    id: int
    cycle: Optional[str] = None
    match_id: Optional[int] = None
    profile_id: int
    opportunity_id: int
    action: str
    reason_code: Optional[str] = None
    note: Optional[str] = None
    score: Optional[float] = None
    scores: Optional[dict] = None
    breakdown: Optional[dict] = None
    rubric_version: Optional[str] = None
    created_ts: int


# ---------------------------------------------------------------------------
# Funding drafts + send (delivery)
# ---------------------------------------------------------------------------


class FundingDraftResponse(BaseModel):
    id: int
    cycle: str
    profile_id: int
    email: str
    filmmaker_name: Optional[str] = None
    subject: str
    html: str
    opportunity_ids: list = []
    status: str = "draft"
    provider_id: Optional[str] = None
    error: Optional[str] = None
    sent_ts: Optional[int] = None
    created_ts: int


class FundingDraftSummary(BaseModel):
    """Lightweight per-issue summary (no html) for build/send reports."""
    profile_id: int
    email: str
    filmmaker_name: Optional[str] = None
    subject: str
    opportunity_count: int
    status: str


class FundingBuildResponse(BaseModel):
    cycle: str
    built: int
    total_opportunities: int
    issues: list[FundingDraftSummary] = []


class FundingSendRequest(BaseModel):
    cycle: str
    dry_run: bool = True                             # SAFE DEFAULT: never blast without opting in


class FundingSendResponse(BaseModel):
    cycle: str
    dry_run: bool
    sent: int
    skipped: int
    failed: int
    issues: list[FundingDraftSummary] = []


class FundingSentPair(BaseModel):
    profile_id: int
    opportunity_id: int
