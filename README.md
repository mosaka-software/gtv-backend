# GTV Backend

FastAPI backend for Guillotine TV. Handles series, episodes, video processing (Bunny.net), payments (Stripe), and auth (Supabase).

## Prerequisites

- **Python 3.10+** — the codebase uses `X | Y` union type syntax introduced in 3.10. Install via Homebrew:
  ```bash
  brew install python@3.10
  ```
- **Homebrew** — if you don't have it: https://brew.sh

## First-time setup

1. **Install dependencies**
   ```bash
   python3.10 -m pip install -r requirements.txt
   ```

2. **Create a `.env` file** in the project root. Copy the structure below and fill in the values (ask a teammate or pull from Railway):
   ```
   # Supabase
   SUPABASE_PROJECT_ID=
   SUPABASE_SERVICE_ROLE_KEY=      # Settings → Data API → service_role (secret key)

   # Bunny.net
   BUNNY_API_KEY=
   BUNNY_LIBRARY_ID=
   BUNNY_PULL_ZONE=
   BUNNY_READ_ONLY_API_KEY=
   BUNNY_TOKEN_AUTH_KEY=           # CDN → Pull Zones → your zone → Security → Token Authentication

   # Stripe
   STRIPE_SECRET_KEY=
   STRIPE_WEBHOOK_SECRET=
   STRIPE_CONNECT_WEBHOOK_SECRET=
   PLATFORM_FEE_PERCENT=0.15

   # Resend (email)
   RESEND_API_KEY=
   RESEND_FROM_EMAIL=

   # App
   ALLOWED_ORIGINS=http://localhost:3000
   FRONTEND_URL=http://localhost:3000
   ```

3. **Run the server**
   ```bash
   make serve
   ```
   The API will be available at `http://localhost:5001`. FastAPI's interactive docs are at `http://localhost:5001/docs`.

## Running tests

```bash
make test
```

## Project structure

```
app/
  main.py          # FastAPI app, middleware, router registration
  dependencies.py  # Shared db + bunny instances
  schemas.py       # Pydantic request/response models
routes/            # One file per feature (episodes, series, stripe, etc.)
database/
  db.py            # Supabase repository layer
utils/             # Bunny, JWT auth, email, error logging, etc.
tests/
```

## Deployment

Deployed on Railway. Push to `main` deploys to production; `staging` branch deploys to staging.

```bash
make deploy   # manual deploy via Railway CLI
```
