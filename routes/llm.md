# Routes

JSON API consumed by the mobile app and React web frontend. Each file defines an `APIRouter` and is included in `app/main.py`.

## Files

- `health.py` — Health check
- `profiles.py` — User profile CRUD (auth required)
- `series.py` — Series CRUD
- `episodes.py` — Episode CRUD, streaming URLs, release logic
- `videos.py` — Bunny CDN video upload
- `stripe.py` — Checkout, payment webhooks, Stripe Connect

## Patterns

- Each file exports `router = APIRouter(tags=[...])` — included in `app/main.py` via `app.include_router(router)`
- Routes access the database via `db` imported from `app.dependencies`
- **Pydantic models** live in `schemas.py` (project root) — request bodies, response models, and enums
- Routes use `response_model=XxxResponse` on decorators for auto-serialization and Swagger docs
- DB `SimpleNamespace` objects are converted via `XxxResponse(**vars(obj))`
- PUT endpoints use Pydantic bodies with `body.model_dump(exclude_unset=True)` for partial updates
- Auth uses FastAPI dependency injection: `user_id: str = Depends(get_current_user)` — only added to routes that need it
- Error responses use `JSONResponse({"error": "..."}, status_code=N)` for backwards compatibility with mobile app

## Authentication

- Mobile app: `Authorization: Bearer <token>` header
- Web app: `access_token` cookie
- `get_current_user` (in `utils/jwt_auth.py`) checks header first, falls back to cookie — same Supabase verification either way
- Auth is opt-in per route via `Depends(get_current_user)`, not global middleware
- Webhook endpoints (`/stripe/webhook`, `/stripe/connect/webhook`) skip JWT auth — they verify Stripe signatures directly

## Adding a New Route

1. Pick the appropriate `routes/<domain>.py` file (or create a new one)
2. Add the endpoint to the existing `router`
3. If creating a new file: define `router = APIRouter(tags=["domain"])` and add `app.include_router(router)` in `app/main.py`

## Endpoint Reference

| Method | Path | Auth | Router | Description |
|---|---|---|---|---|
| GET | `/health` | No | health | Health check |
| POST | `/profiles` | JWT | profiles | Create profile during onboarding |
| GET | `/profiles` | JWT | profiles | Get authenticated user's profile |
| PUT | `/profiles` | JWT | profiles | Update profile fields (JSON body) |
| POST | `/series` | No | series | Create series |
| GET | `/series` | No | series | List all series |
| PUT | `/series/{series_id}` | No | series | Update series fields (JSON body) |
| GET | `/series/by-id/{series_id}` | No | series | Get single series by numeric ID |
| GET | `/series/{owner_id}` | No | series | List series by owner |
| POST | `/episode` | No | episodes | Create episode with release type |
| PUT | `/episode/{episode_id}` | No | episodes | Update episode fields (JSON body) |
| DELETE | `/episode/{episode_id}` | No | episodes | Delete episode |
| GET | `/episodes/{series_id}` | No | episodes | List episodes by series (with release checks) |
| GET | `/episode/stream/{episode_id}` | JWT | episodes | Signed stream URL (access check) |
| POST | `/videos/create-upload` | No | videos | Bunny video placeholder + TUS credentials |
| POST | `/checkout/create-session` | No | stripe | Stripe checkout session |
| POST | `/stripe/webhook` | Stripe sig | stripe | Payment webhook |
| POST | `/stripe/connect` | No | stripe | Create/resume Stripe Connect onboarding |
| POST | `/stripe/connect/refresh` | No | stripe | Refresh onboarding link |
| GET | `/stripe/connect/status` | No | stripe | Check connect account status |
| POST | `/stripe/connect/webhook` | Stripe sig | stripe | Connect account update webhook |
