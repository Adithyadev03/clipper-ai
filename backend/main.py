import sys
import asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

try:
    import av
    _orig_av_open = av.open

    def _compat_av_open(*args, **kwargs):
        kwargs.pop("metadata_errors", None)
        return _orig_av_open(*args, **kwargs)

    av.open = _compat_av_open
except Exception:
    pass

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.config import CLIPS_DIR, FRONTEND_DIR, THUMBNAILS_DIR
from backend.database import close_db, init_db
from backend.routes.clips import router as clips_router
from backend.routes.processing import router as processing_router
from backend.routes.upload import router as upload_router
from backend.routes.websocket import router as websocket_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("clipper")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager handling startup and shutdown events."""
    logger.info("Starting up ClipperAI backend: Initializing database...")
    await init_db()
    logger.info("Database initialized successfully.")
    yield
    logger.info("Shutting down ClipperAI backend: Closing database...")
    await close_db()
    logger.info("Database connection closed.")


# Initialize FastAPI application
app = FastAPI(
    title="ClipperAI",
    description="AI-Powered Podcast Clipping",
    version="1.0.0",
    lifespan=lifespan,
)

# Add CORS middleware (allow all origins for local development)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API and WebSocket routers
app.include_router(upload_router)
app.include_router(processing_router)
app.include_router(clips_router)
app.include_router(websocket_router)

# Mount static file storage endpoints
# Ensure storage directories exist before mounting
CLIPS_DIR.mkdir(parents=True, exist_ok=True)
THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)

app.mount(
    "/api/storage/clips",
    StaticFiles(directory=str(CLIPS_DIR)),
    name="clips_storage",
)
app.mount(
    "/api/storage/thumbnails",
    StaticFiles(directory=str(THUMBNAILS_DIR)),
    name="thumbnails_storage",
)

# Mount frontend static files LAST so API and storage routes take priority
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)
app.mount(
    "/",
    StaticFiles(directory=str(FRONTEND_DIR), html=True),
    name="frontend",
)
