"""Video processing pipeline orchestration API routes."""

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, status

from backend.database import get_transcript_by_video, get_video, update_video
from backend.models import ProcessRequest, VideoMeta
from backend.pipeline.manager import pipeline_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["processing"])


def _to_video_meta(record: dict[str, Any]) -> VideoMeta:
    """Safely convert a DB video dict to a VideoMeta model."""
    valid_keys = set(VideoMeta.model_fields.keys())
    filtered = {k: v for k, v in record.items() if k in valid_keys}
    return VideoMeta(**filtered)


@router.post("/videos/{video_id}/process", response_model=VideoMeta)
async def start_processing(video_id: str, request: ProcessRequest) -> VideoMeta:
    """Trigger background AI pipeline processing for an uploaded video.

    Validates that the video exists and is in a state eligible for processing
    ('uploaded' or 'error' to allow retries, or 'cancelled').
    """
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )

    allowed_statuses = {"uploaded", "error", "cancelled"}
    if video.get("status") not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot process video in '{video.get('status')}' state. "
                "Only 'uploaded', 'error', or 'cancelled' videos can be started."
            ),
        )

    # Update database record to queued state
    updated = await update_video(
        video_id=video_id,
        status="queued",
        clip_mode=request.mode,
        target_duration=request.target_duration,
        error_message="",
    )

    # Launch pipeline processing in background task (fire-and-forget)
    asyncio.create_task(
        pipeline_manager.process_video(
            video_id=video_id,
            mode=request.mode,
            target_duration=request.target_duration,
            framing_mode=request.framing_mode,
            censor_profanity=request.censor_profanity,
            screen_shake=request.screen_shake,
            animated_emojis=request.animated_emojis,
        )
    )

    return _to_video_meta(updated if updated else video)


@router.get("/videos/{video_id}/transcript")
async def get_video_transcript(video_id: str) -> dict[str, Any]:
    """Retrieve full transcript and word-level timestamps for a video."""
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )

    transcript = await get_transcript_by_video(video_id)
    if not transcript:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No transcript found for video '{video_id}'. Processing might not have run yet.",
        )

    return transcript


@router.post("/videos/{video_id}/cancel")
async def cancel_processing(video_id: str) -> dict[str, Any]:
    """Cancel any active processing for a video and mark status as cancelled."""
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )

    # If pipeline manager implements explicit cancellation, invoke it
    if hasattr(pipeline_manager, "cancel_video"):
        try:
            cancel_fn = getattr(pipeline_manager, "cancel_video")
            if asyncio.iscoroutinefunction(cancel_fn):
                await cancel_fn(video_id)
            else:
                cancel_fn(video_id)
        except Exception as exc:
            logger.warning("Error signalling cancellation to pipeline_manager: %s", exc)

    await update_video(video_id, status="cancelled")

    return {
        "message": "Processing cancellation requested successfully.",
        "video_id": video_id,
        "status": "cancelled",
    }
