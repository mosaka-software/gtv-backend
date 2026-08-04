# Routes

JSON API consumed by the mobile app and React web frontend. Each file defines an `APIRouter` and is included in `app/main.py`.

## Files

- `health.py` — Health check
- `profiles.py` — User profile CRUD (auth required)
- `series.py` — Series CRUD (auth + ownership for writes)
- `episodes.py` — Episode CRUD, streaming URLs, release logic (auth + ownership for writes)
- `series_display.py` — Cover art / display settings (auth + ownership for writes)
- `videos.py` — Bunny CDN video upload (auth required)
- `events.py` — Event CRUD, free RSVP, ticket holder listing, my-tickets (auth + ownership for writes)
- `stripe.py` — Checkout, payment webhooks, Stripe Connect (auth required except webhooks). **Charge model: direct charges + Managed Risk + Dory takes 0.** Sessions created on the creator's connected account (`stripe_account=` param). Patron pays `price + surcharge`; Stripe fee comes off the creator's balance; creator nets `price`. Webhook routing: payment + dispute events fire on the connected account and arrive at `/stripe/connect/webhook` (where `_handle_successful_payment` lives). Payment-completion handler branches on `content_type`: episode→user_access, event→event_registration. `/stripe/webhook` is a near-empty defensive fallback. Disputes fire a Slack alert via `SLACK_DISPUTES_WEBHOOK_URL` (see `utils/slack.py`); Dory submits evidence on behalf of creators via the Stripe Dashboard.
- `analytics.py` — Event ingestion (no auth) + dashboard metrics (password-protected via `X-Dashboard-Password` header vs `DASHBOARD_PASSWORD` env var)
- `funding.py` — Sow Fund Radar funding-newsletter intake + learning loop + delivery. Public survey submission (`POST /funding/profiles`, upsert-by-email), dashboard-password export for the matching pipeline, and tokenized confirm/unsubscribe/delete. Demographics (survey field 15) are consent-gated: rejected with 400 unless `consent_demographics=true`, and never stored without consent. Tokens are `HMAC(email, FUNDING_TOKEN_SECRET)`. Double-opt-in confirmation email is best-effort (a mail failure never fails the signup). **Learning loop:** matcher pushes proposed matches per cycle (`/funding/matches`), Lani reviews in the admin Matches tab writing to the append-only corrections log (`/funding/corrections`). **Delivery:** `/funding/drafts/build` renders one issue per filmmaker from a cycle's APPROVED corrections (approve/boost/pin, latest-action-wins, ordered pin→boost→approve) into `funding_drafts`; `/funding/drafts/send` **defaults to dry-run** and only mails confirmed+active filmmakers (Resend via `utils/email.send_funding_issue_email`, rendered by `utils/funding_render.render_issue`), firing one Slack summary (`SLACK_FUNDING_WEBHOOK_URL`) on a real send; `/funding/sent-pairs` exposes delivered (profile, opportunity) pairs as the matcher's repeat filter. **Runway signal:** `utils/runway.runway_category` derives an advisory tight/moderate/ample/rolling badge from the deadline-vs-burden relationship — it is NOT a gate (the matcher stopped filtering on runway; only genuinely closed deadlines are excluded). The email renders it as a badge per opportunity card; the review dashboard shows it as a chip (carried on the match's `flags` as `runway:<cat>`).

## Patterns

- Each file exports `router = APIRouter(tags=[...])` — included in `app/main.py` via `app.include_router(router)`
- Routes access the database via `db` imported from `app.dependencies`
- **Pydantic models** live in `app/schemas.py` — request bodies, response models, and enums
- Routes use `response_model=XxxResponse` on decorators for auto-serialization and Swagger docs
- DB `SimpleNamespace` objects are converted via `XxxResponse(**vars(obj))`
- PUT endpoints use Pydantic bodies with `body.model_dump(exclude_unset=True)` for partial updates
- Auth uses FastAPI dependency injection: `user_id: str = Depends(get_current_user)`
- Error responses use `JSONResponse({"error": "..."}, status_code=N)` for backwards compatibility with mobile app

## Access Model

- **Public** — no auth. Read-only browse endpoints (series, episodes, display).
- **Viewer** — JWT required. Purchasing content, streaming episodes.
- **Creator** — JWT + ownership check. Mutating series/episodes/display the user owns.
- **Self** — JWT required. Acting on own Stripe Connect account (user derived from JWT).
- **Webhook** — Stripe signature verification (no JWT).

Identity (`owner_id`, `customer_id`, `user_id`) is always derived from the JWT — never accepted from request body or query params.

## Authentication

- Mobile app: `Authorization: Bearer <token>` header
- Web app: `access_token` cookie (or Authorization header)
- `get_current_user` (in `utils/jwt_auth.py`) checks header first, falls back to cookie — same Supabase verification either way
- Auth is enforced per route via `Depends(get_current_user)`
- Webhook endpoints (`/stripe/webhook`, `/stripe/connect/webhook`) skip JWT auth — they verify Stripe signatures directly
- Ownership checks: fetch the series, verify `series.owner_id == user_id`, return 403 if not

## Adding a New Route

1. Pick the appropriate `routes/<domain>.py` file (or create a new one)
2. Add the endpoint to the existing `router`
3. Add `Depends(get_current_user)` if the route mutates data or is user-specific
4. Add ownership check if the route modifies a resource (series, episode, display)
5. If creating a new file: define `router = APIRouter(tags=["domain"])` and add `app.include_router(router)` in `app/main.py`

## Endpoint Reference

| Method | Path | Auth | Router | Description |
|---|---|---|---|---|
| GET | `/health` | No | health | Health check |
| POST | `/profiles` | JWT | profiles | Create profile during onboarding |
| GET | `/profiles` | JWT | profiles | Get authenticated user's profile |
| PUT | `/profiles` | JWT | profiles | Update profile fields (JSON body) |
| POST | `/series` | JWT (creator) | series | Create series (owner derived from JWT) |
| GET | `/series` | No | series | List all series |
| PUT | `/series/{series_id}` | JWT + owner | series | Update series fields (JSON body) |
| GET | `/series/by-id/{series_id}` | No | series | Get single series by numeric ID |
| GET | `/series/by-slug/{slug}` | No | series | Get single series by URL slug |
| GET | `/series/{owner_id}` | No | series | List series by owner |
| GET | `/series/{series_id}/display` | No | series_display | Get display settings (auto-creates if missing) |
| PUT | `/series/{series_id}/display` | JWT + owner | series_display | Update display settings |
| POST | `/episode` | JWT + owner | episodes | Create episode with release type |
| PUT | `/episode/{episode_id}` | JWT + owner | episodes | Update episode fields (JSON body) |
| DELETE | `/episode/{episode_id}` | JWT + owner | episodes | Delete episode |
| GET | `/episode/{episode_id}` | Optional JWT | episodes | Get single episode (computed fundraise/release fields; `has_access` when authenticated; hidden episodes only return to the owner) |
| GET | `/episodes/{series_id}` | No | episodes | List episodes by series (with release checks) |
| GET | `/episode/stream/{episode_id}` | JWT | episodes | Signed stream URL (access check) |
| POST | `/videos/create-upload` | JWT | videos | Bunny video placeholder + TUS credentials |
| POST | `/events` | JWT + owner | events | Create event (creator from JWT, ownership via series) |
| PUT | `/events/{event_id}` | JWT + owner | events | Update event fields (JSON body) |
| DELETE | `/events/{event_id}` | JWT + owner | events | Soft-delete event |
| GET | `/events/series/{series_id}` | No | events | List events by series |
| GET | `/events/{event_id}` | No | events | Get single event with tickets_sold |
| POST | `/events/{event_id}/register` | JWT | events | Free RSVP (returns ticket_id) |
| GET | `/events/{event_id}/registrations` | JWT + owner | events | List ticket holders |
| GET | `/events/my-tickets` | JWT | events | List user's tickets with event+series info |
| POST | `/checkout/create-session` | JWT | stripe | Stripe checkout session (customer from JWT). Optional `success_url`/`cancel_url` query params override redirect URLs |
| POST | `/checkout/create-guest-session` | No | stripe | Stripe checkout session for unauthenticated buyers. `guest_id` (frontend UUID prefixed `guest_`) stored in metadata; webhook resolves to Supabase user via buyer's email |
| POST | `/stripe/webhook` | Stripe sig | stripe | Payment webhook |
| POST | `/stripe/connect` | JWT | stripe | Create/resume Stripe Connect onboarding (user from JWT). Optional `return_url`/`refresh_url` query params override redirect URLs |
| POST | `/stripe/connect/refresh` | JWT | stripe | Refresh onboarding link (user from JWT). Optional `return_url`/`refresh_url` query params override redirect URLs |
| GET | `/stripe/connect/status` | JWT | stripe | Check connect account status (user from JWT) |
| POST | `/stripe/connect/webhook` | Stripe sig | stripe | Connect account update webhook |
| POST | `/analytics/events` | No | analytics | Ingest behavioral event (fire-and-forget, always 201) |
| POST | `/analytics/errors` | No | analytics | Ingest error event (fire-and-forget, always 201) |
| GET | `/analytics/dashboard/users` | Dashboard PW | analytics | DAU/WAU/MAU, user growth, D1/D7/D30/M1 retention |
| GET | `/analytics/dashboard/system` | Dashboard PW | analytics | Error counts, error rate, recent errors |
| GET | `/analytics/dashboard/revenue` | Dashboard PW | analytics | MRR, ARR, ACV, customer count, monthly growth |
| POST | `/funding/profiles` | No | funding | Submit funding survey; upsert-by-email; consent-gates demographics; fires double-opt-in email; returns `{id}` |
| GET | `/funding/profiles` | Dashboard PW | funding | Export profiles for the matcher; optional `?since_ts=` |
| GET | `/funding/profiles/confirm` | Token (`e`,`t`) | funding | Confirm double-opt-in email |
| PUT | `/funding/profiles/unsubscribe` | Token (`e`,`t`) | funding | Set status=unsubscribed |
| DELETE | `/funding/profiles` | Token (`e`,`t`) | funding | Hard-delete on request (privacy promise) |
| GET | `/funding/opportunities` | Dashboard PW | funding | List opportunities (optional `?status=needs_review\|active\|expired`); review-page feed + matcher source |
| POST | `/funding/opportunities` | Dashboard PW | funding | Create opportunity (hand-add or scout push); always lands `needs_review` |
| PUT | `/funding/opportunities/{id}` | Dashboard PW | funding | Edit attributes / verify — `status→active` stamps `verified_ts`, making it matchable |
| DELETE | `/funding/opportunities/{id}` | Dashboard PW | funding | Delete an opportunity |
| POST | `/funding/matches` | Dashboard PW | funding | Upsert a batch of proposed matches for a cycle (matcher push; upsert by cycle+profile+opportunity) |
| GET | `/funding/matches` | Dashboard PW | funding | List matches for review (`?cycle=`, defaults to the latest cycle) |
| POST | `/funding/corrections` | Dashboard PW | funding | Append one correction (approve/reject/boost/pin + reason_code); **append-only** training log |
| GET | `/funding/corrections` | Dashboard PW | funding | Export corrections for rubric updates (`?since_ts=`) |
| POST | `/funding/drafts/build` | Dashboard PW | funding | Build one issue per filmmaker from a cycle's approved corrections (`?cycle=`); upsert-by-(cycle,profile); skips already-sent |
| GET | `/funding/drafts` | Dashboard PW | funding | List built issues for a cycle (`?cycle=`, includes rendered html for preview) |
| POST | `/funding/drafts/send` | Dashboard PW | funding | Send a cycle's drafts. **Defaults to dry-run**; `dry_run=false` to actually mail. Confirmed+active only; one Slack summary on real send |
| GET | `/funding/sent-pairs` | Dashboard PW | funding | Delivered (profile_id, opportunity_id) pairs — the matcher's repeat filter |
