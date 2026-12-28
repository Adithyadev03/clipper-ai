"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── Paths ─────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
UPLOADS_DIR = STORAGE_DIR / "uploads"
CLIPS_DIR = STORAGE_DIR / "clips"
TRANSCRIPTS_DIR = STORAGE_DIR / "transcripts"
THUMBNAILS_DIR = STORAGE_DIR / "thumbnails"
EXPORTS_DIR = STORAGE_DIR / "exports"
DB_PATH = STORAGE_DIR / "clipper.db"
FRONTEND_DIR = BASE_DIR.parent / "frontend"

# Create all directories on import
for d in [UPLOADS_DIR, CLIPS_DIR, TRANSCRIPTS_DIR, THUMBNAILS_DIR, EXPORTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ── FFmpeg & Hardware Acceleration ───────────────────────────────────────
FFMPEG_PATH = os.getenv("FFMPEG_PATH", "ffmpeg")
FFPROBE_PATH = os.getenv("FFPROBE_PATH", "ffprobe")
# Options: "auto", "h264_qsv" (Intel), "h264_nvenc" (NVIDIA), "h264_amf" (AMD), "libx264" (CPU)
HWACCEL_ENCODER = os.getenv("HWACCEL_ENCODER", "auto")

# ── Whisper ───────────────────────────────────────────────────────────────
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

# ── OpenAI / LLM ─────────────────────────────────────────────────────────
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# ── Processing ────────────────────────────────────────────────────────────
MAX_UPLOAD_SIZE_GB = float(os.getenv("MAX_UPLOAD_SIZE_GB", "5"))
MAX_UPLOAD_SIZE_BYTES = int(MAX_UPLOAD_SIZE_GB * 1024 * 1024 * 1024)
OUTPUT_WIDTH = int(os.getenv("OUTPUT_WIDTH", "1080"))
OUTPUT_HEIGHT = int(os.getenv("OUTPUT_HEIGHT", "1920"))
DEFAULT_CLIP_DURATION = int(os.getenv("DEFAULT_CLIP_DURATION", "40"))
MAX_CLIPS_PER_VIDEO = int(os.getenv("MAX_CLIPS_PER_VIDEO", "20"))
DEFAULT_PROGRESS_BAR_STYLE = os.getenv("DEFAULT_PROGRESS_BAR_STYLE", "smooth")
DEFAULT_PROGRESS_BAR_COLOR = os.getenv("DEFAULT_PROGRESS_BAR_COLOR", "#6366F1")
DEFAULT_PROGRESS_BAR_HEIGHT = int(os.getenv("DEFAULT_PROGRESS_BAR_HEIGHT", "10"))

# ── Server ────────────────────────────────────────────────────────────────
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
