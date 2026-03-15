from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from utils.logging_config import LoggingMiddleware
from routes.health import router as health_router
from routes.profiles import router as profiles_router
from routes.series import router as series_router
from routes.episodes import router as episodes_router
from routes.videos import router as videos_router
from routes.stripe import router as stripe_router

app = FastAPI()

# Middleware — CORSMiddleware must be outermost (added last)
app.add_middleware(LoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(health_router)
app.include_router(profiles_router)
app.include_router(series_router)
app.include_router(episodes_router)
app.include_router(videos_router)
app.include_router(stripe_router)
