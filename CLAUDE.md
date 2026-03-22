# GTV Backend (FastAPI)

FastAPI-based backend for the GTV streaming platform.

## Tech Stack

- **Framework**: FastAPI (Python, Uvicorn)
- **Database**: Supabase PostgreSQL
- **Auth**: Supabase Auth (JWT) via FastAPI dependency injection
- **Payments**: Stripe + Stripe Connect
- **Video**: Bunny CDN

## Project Structure

```
gtv_backend_fastapi/
├── app/
│   ├── main.py             # FastAPI app, middleware, router includes
│   ├── dependencies.py     # Shared singletons (db, bunny)
│   └── schemas.py          # Pydantic request/response models
├── database/               # DB layer (see database/llm.md)
├── routes/                 # API routes (see routes/llm.md)
├── tests/                  # Pytest test suite + conftest.py
├── utils/                  # Auth, Bunny CDN, release logic, logging
```

## Key Conventions

- Database access is through `db` imported from `app.dependencies`
- Bunny CDN access is through `bunny` imported from `app.dependencies`
- Each route file defines `router = APIRouter(tags=[...])` and is included in `app/main.py`
- Authentication uses FastAPI dependency injection: `user_id: str = Depends(get_current_user)`

## Topic Guides

- **Database schemas, repositories, adding tables**: `database/llm.md`
- **Routes, auth pattern, endpoint reference, adding routes**: `routes/llm.md`

## Wrapping Up Changes

After completing work, update the relevant `llm.md` files so future sessions have accurate context:

- **Added/changed a table or repository?** → Update `database/llm.md`
- **Added/changed an API route?** → Update `routes/llm.md`
- **Changed project structure or conventions?** → Update this file (`CLAUDE.md`)
- **Changed `schemas.py`?** → Deploy the backend first, then rebuild the web app. The React frontend (`gtv_web_react`) auto-generates its TypeScript types by fetching the OpenAPI spec from the production backend during `build`/`deploy`.

## Development Workflow (Test-Driven)

When adding new features or endpoints, follow test-driven development:

1. **Write tests first** — model the expected behavior (request/response shape, status codes, error cases) in a test file under `tests/`
2. **Watch tests fail** — run `make test` to confirm the tests fail as expected
3. **Write the implementation** — add schemas, routes, and DB methods until all tests pass
4. **Refactor if needed** — clean up with passing tests as a safety net
5. **Update docs** — update `CLAUDE.md`, `routes/llm.md`, and/or `database/llm.md` so future sessions have accurate context

This applies to new routes, schema changes, and business logic. Bug fixes should also start with a failing test that reproduces the bug.

Test fixtures live in `tests/conftest.py` (mock db, mock bunny, auth override, TestClient). See existing tests for patterns.

## Commands

- `make serve` — run the dev server (port 5001, with reload)
- `make test` — run test suite with coverage
- `make deploy` — deploy to Railway

## API Docs

FastAPI auto-generates interactive API docs from route definitions:

- **Local**: `http://localhost:5001/docs` (Swagger UI) / `http://localhost:5001/redoc`
- **Production**: `https://gtv-backend-fastapi-production.up.railway.app/docs` / `https://gtv-backend-fastapi-production.up.railway.app/redoc`
