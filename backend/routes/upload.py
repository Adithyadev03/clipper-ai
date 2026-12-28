"""Video upload and video management API routes."""

import asyncio
import json
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from backend.config import FFPROBE_PATH, MAX_UPLOAD_SIZE_BYTES, UPLOADS_DIR
from backend.database import (
    create_video,
    delete_clips_by_video,
    delete_video,
    get_all_videos,
    get_clips_by_video,
    get_video,
    update_video,
)
from backend.models import VideoMeta

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["videos"])

ALLOWED_EXTENSIONS = {"mp4", "mov", "avi", "mkv", "webm", "flv", "wmv"}
CHUNK_SIZE = 1024 * 1024  # 1 MB chunk streaming


async def _probe_video(video_path: str) -> dict[str, Any]:
    """Run ffprobe to extract video metadata.

    Returns dict with keys: duration, width, height, fps, codec.
    """
    cmd = [
        FFPROBE_PATH,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
    except Exception as exc:
        logger.warning("Failed to invoke ffprobe on %s: %s", video_path, exc)
        return {
            "duration": 0.0,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "codec": "",
        }

    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="replace")
        logger.warning("ffprobe returned exit code %d: %s", proc.returncode, err_msg)
        return {
            "duration": 0.0,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "codec": "",
        }

    try:
        data = json.loads(stdout.decode("utf-8", errors="replace"))
    except Exception as exc:
        logger.warning("Failed to parse ffprobe JSON output: %s", exc)
        return {
            "duration": 0.0,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "codec": "",
        }

    streams = data.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    format_info = data.get("format", {})

    # Duration: prefer format.duration, fallback to video stream duration
    duration = 0.0
    if "duration" in format_info:
        try:
            duration = float(format_info["duration"])
        except (ValueError, TypeError):
            pass
    elif video_stream and "duration" in video_stream:
        try:
            duration = float(video_stream["duration"])
        except (ValueError, TypeError):
            pass

    width = 0
    height = 0
    codec = ""
    fps = 0.0

    if video_stream:
        width = int(video_stream.get("width", 0) or 0)
        height = int(video_stream.get("height", 0) or 0)
        codec = str(video_stream.get("codec_name", ""))

        # FPS calculation from r_frame_rate or avg_frame_rate
        r_rate = video_stream.get("r_frame_rate", "")
        avg_rate = video_stream.get("avg_frame_rate", "")
        rate_str = r_rate if r_rate and r_rate != "0/0" else avg_rate

        if "/" in rate_str:
            try:
                num, den = rate_str.split("/", 1)
                den_val = float(den)
                if den_val > 0:
                    fps = round(float(num) / den_val, 2)
            except Exception:
                pass
        else:
            try:
                fps = round(float(rate_str), 2)
            except Exception:
                pass

    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "codec": codec,
    }


def _to_video_meta(record: dict[str, Any]) -> VideoMeta:
    """Safely convert a DB video dict to a VideoMeta model."""
    valid_keys = set(VideoMeta.model_fields.keys())
    filtered = {k: v for k, v in record.items() if k in valid_keys}
    return VideoMeta(**filtered)


@router.post("/upload", response_model=VideoMeta, status_code=status.HTTP_201_CREATED)
async def upload_video(file: UploadFile = File(...)) -> VideoMeta:
    """Upload a video file, probe its metadata with ffprobe, and persist in database."""
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No filename provided in upload.",
        )

    # Validate extension
    file_path_obj = Path(file.filename)
    extension = file_path_obj.suffix.lower().lstrip(".")
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported video format '.{extension}'. "
                f"Supported formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            ),
        )

    video_id = str(uuid.uuid4())
    safe_name = file_path_obj.name
    saved_filename = f"{video_id}_{safe_name}"
    destination_path = UPLOADS_DIR / saved_filename

    # Stream chunks to disk and guard against file size limits
    total_bytes = 0
    try:
        with open(destination_path, "wb") as buffer:
            while chunk := await file.read(CHUNK_SIZE):
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_SIZE_BYTES:
                    # Clean up partial file and raise 413
                    buffer.close()
                    destination_path.unlink(missing_ok=True)
                    max_gb = MAX_UPLOAD_SIZE_BYTES / (1024 * 1024 * 1024)
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Uploaded file exceeds maximum limit of {max_gb:.1f} GB.",
                    )
                buffer.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        destination_path.unlink(missing_ok=True)
        logger.error("Error writing uploaded file to disk: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save uploaded file.",
        ) from exc
    finally:
        await file.close()

    # Create video record in DB
    created = await create_video(
        video_id=video_id,
        filename=saved_filename,
        original_filename=safe_name,
        path=str(destination_path),
        file_size=total_bytes,
    )

    # Probe metadata with ffprobe
    metadata = await _probe_video(str(destination_path))
    updated = await update_video(
        video_id=video_id,
        duration=metadata["duration"],
        width=metadata["width"],
        height=metadata["height"],
        fps=metadata["fps"],
        codec=metadata["codec"],
    )

    video_record = updated if updated else created
    return _to_video_meta(video_record)


@router.get("/videos", response_model=list[VideoMeta])
async def list_videos() -> list[VideoMeta]:
    """Return all uploaded videos ordered by creation time descending."""
    videos = await get_all_videos()
    return [_to_video_meta(v) for v in videos]


@router.get("/videos/{video_id}", response_model=VideoMeta)
async def get_video_detail(video_id: str) -> VideoMeta:
    """Return details for a single video."""
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )
    return _to_video_meta(video)


@router.delete("/videos/{video_id}")
async def delete_video_endpoint(video_id: str) -> dict[str, Any]:
    """Delete video record, associated clips, and files from disk."""
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )

    # Remove all clip output files and thumbnails
    clips = await get_clips_by_video(video_id)
    for clip in clips:
        if clip.get("output_path"):
            try:
                Path(clip["output_path"]).unlink(missing_ok=True)
            except Exception as e:
                logger.warning("Could not delete clip file %s: %s", clip["output_path"], e)
        if clip.get("thumbnail_path"):
            try:
                Path(clip["thumbnail_path"]).unlink(missing_ok=True)
            except Exception as e:
                logger.warning("Could not delete thumbnail %s: %s", clip["thumbnail_path"], e)

    # Remove main video file
    if video.get("path"):
        try:
            Path(video["path"]).unlink(missing_ok=True)
        except Exception as e:
            logger.warning("Could not delete source video %s: %s", video["path"], e)

    # Delete records from DB
    await delete_clips_by_video(video_id)
    await delete_video(video_id)

    return {
        "message": "Video, clips, and associated storage files deleted successfully.",
        "id": video_id,
    }
