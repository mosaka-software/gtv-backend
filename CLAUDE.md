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
│   └── dependencies.py     # Shared singletons (db, bunny)
├── database/               # DB layer (see database/llm.md)
├── routes/                 # API routes (see routes/llm.md)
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

## Commands

- `make serve` — run the dev server (port 5001, with reload)
- `make deploy` — deploy to Railway

## API Docs

FastAPI auto-generates interactive API docs from route definitions:

- **Local**: `http://localhost:5001/docs` (Swagger UI) / `http://localhost:5001/redoc`
- **Production**: `https://guillotine-api-production.up.railway.app/docs` / `https://guillotine-api-production.up.railway.app/redoc`
