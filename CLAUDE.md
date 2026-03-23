# GTV Backend (FastAPI)

> **After context compaction**: Re-read this file and any relevant `llm.md` files before continuing work. Key facts: deploy by pushing to `main` (Railway auto-deploys), run migrations in Supabase SQL editor BEFORE deploying, test with `/Users/macbrennan/opt/anaconda3/envs/guillotine/bin/python -m pytest tests/ -v`.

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

- **Added/changed a column or table?** → Write a migration file in `database/migrations/` and update `database/llm.md`. See "Database Migrations" below.
- **Added/changed a repository?** → Update `database/llm.md`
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

## Database Migrations

The database schema is managed through sequential SQL migration files in `database/migrations/`. Supabase does NOT auto-migrate — migrations must be run manually.

### When a migration is needed

Any change that touches the database schema requires a migration:
- Adding or removing a column
- Adding or removing a table
- Changing column types, defaults, or constraints
- Adding indexes, policies, or storage buckets

Code-only changes (new routes, schema validation, business logic) do NOT need a migration.

### How to create and run a migration

1. **Create a migration file** in `database/migrations/` numbered sequentially (e.g., `002_add_foo.sql`). Check existing files to find the next number.
2. **Write idempotent SQL** — use `IF NOT EXISTS` / `IF EXISTS` so the migration is safe to run more than once.
3. **Run the migration in the Supabase SQL editor** — copy-paste the SQL and execute it. This must happen BEFORE deploying the backend code that depends on the new schema.
4. **Update `database/llm.md`** — add the new migration to the Schema Reference list and update the Current Tables section if columns/tables changed.

### Why this matters

The backend code assumes the database schema matches what the code expects. If you deploy code that references a column that doesn't exist yet, the app will crash in production. Always run migrations first, deploy second.

## Deploy Workflow

The backend's OpenAPI spec is the single source of truth for the React frontend's TypeScript types. When backend schemas change, follow this order:

1. **Run database migrations** → See "Database Migrations" above. Must be done BEFORE deploying.
2. **Push backend to main** → Railway auto-deploys via GitHub integration (do NOT use `make deploy`)
3. **Verify deploy is live** → Check `/docs` on production
4. **Regenerate frontend types** → Run `npm run generate-types` in `gtv_web_react` (fetches from production URL)
5. **Commit and push the web app** with updated types

Do NOT skip step 1 — the database schema must match what the code expects. Do NOT skip step 2 — the web app must always match what's deployed in production.

## Commands

- `make serve` — run the dev server (port 5001, with reload)
- `make test` — run test suite with coverage
- Deploy: push to `main` branch (Railway auto-deploys via GitHub integration)

## API Docs

FastAPI auto-generates interactive API docs from route definitions:

- **Local**: `http://localhost:5001/docs` (Swagger UI) / `http://localhost:5001/redoc`
- **Production**: `https://gtv-backend-fastapi-production.up.railway.app/docs` / `https://gtv-backend-fastapi-production.up.railway.app/redoc`
