from dotenv import load_dotenv
load_dotenv()

import os
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from utils.logging_config import LoggingMiddleware
from utils.error_logging import log_error
from routes.health import router as health_router
from routes.profiles import router as profiles_router
from routes.series import router as series_router
from routes.episodes import router as episodes_router
from routes.events import router as events_router
from routes.videos import router as videos_router
from routes.series_display import router as series_display_router
from routes.stripe import router as stripe_router
from routes.analytics import router as analytics_router
from routes.whitelist import router as whitelist_router
from routes.webhooks import router as webhooks_router
from routes.admin import router as admin_router
from routes.funding import router as funding_router

app = FastAPI()


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    content_type = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in content_type:
        return JSONResponse(
            {"error": "This endpoint now requires JSON. Please update your app to the latest version."},
            status_code=415,
        )
    return JSONResponse({"error": exc.errors()}, status_code=422)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    log_error(
        error_type="unhandled_exception",
        error_message=str(exc),
        endpoint=request.url.path,
        exc=exc,
    )
    return JSONResponse({"error": "Internal server error"}, status_code=500)


# Middleware — CORSMiddleware must be outermost (added last)
# allow_origins=["*"] + allow_credentials=True is forbidden by the CORS spec —
# browsers reject it. Use explicit origins from ALLOWED_ORIGINS env var instead.
_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000")
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(LoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(health_router)
app.include_router(profiles_router)
app.include_router(series_router)
app.include_router(episodes_router)
app.include_router(events_router)
app.include_router(series_display_router)
app.include_router(videos_router)
app.include_router(stripe_router)
app.include_router(analytics_router)
app.include_router(whitelist_router)
app.include_router(webhooks_router)
app.include_router(admin_router)
app.include_router(funding_router)
