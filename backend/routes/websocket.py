"""WebSocket routes for real-time video processing updates."""

import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.database import get_video
from backend.models import ProgressUpdate
from backend.pipeline.manager import pipeline_manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/{video_id}")
async def websocket_video_status(websocket: WebSocket, video_id: str) -> None:
    """Provide real-time progress broadcast for video processing over WebSocket.

    1. Accepts WebSocket connection.
    2. Registers connection with pipeline_manager.
    3. Sends current status of the video as initial ProgressUpdate message.
    4. Keeps connection alive until client disconnects or an error occurs.
    5. Cleanly unregisters on disconnection.
    """
    await websocket.accept()
    pipeline_manager.register_ws(video_id, websocket)
    logger.info("WebSocket connected for video: %s", video_id)

    try:
        # Fetch current video status from database to send initial state
        video = await get_video(video_id)
        if video:
            current_status = video.get("status", "connected")
            error_msg = video.get("error_message", "")
            stage_map: dict[str, tuple[int, float]] = {
                "uploaded": (0, 0.0),
                "queued": (0, 0.0),
                "extracting_audio": (1, 10.0),
                "transcribing": (2, 25.0),
                "detecting_moments": (3, 50.0),
                "cutting_clips": (4, 65.0),
                "reframing": (5, 80.0),
                "burning_subtitles": (6, 95.0),
                "completed": (6, 100.0),
                "error": (0, 0.0),
                "cancelled": (0, 0.0),
            }
            stage_num, default_pct = stage_map.get(current_status, (0, 0.0))

            if current_status == "error":
                status_desc = f"Processing error: {error_msg}" if error_msg else "Processing failed. Click Retry to try again."
            elif current_status == "completed":
                status_desc = "Clips ready!"
            elif current_status == "uploaded":
                status_desc = "Video uploaded and ready for processing."
            else:
                status_desc = f"Processing ({current_status})..."

            initial_update = ProgressUpdate(
                video_id=video_id,
                stage=current_status,
                stage_number=stage_num,
                total_stages=6,
                progress=default_pct,
                message=status_desc,
                error=error_msg,
            )
        else:
            initial_update = ProgressUpdate(
                video_id=video_id,
                stage="not_found",
                stage_number=0,
                total_stages=6,
                progress=0.0,
                message=f"Video '{video_id}' not found in database.",
            )

        await websocket.send_text(initial_update.model_dump_json())

        # Keep connection open and handle incoming messages (e.g. ping/pong)
        while True:
            text_data = await websocket.receive_text()
            if text_data.strip().lower() == "ping":
                await websocket.send_text("pong")

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected gracefully for video: %s", video_id)
    except Exception as exc:
        logger.warning("WebSocket exception for video %s: %s", video_id, exc)
    finally:
        pipeline_manager.unregister_ws(video_id, websocket)
        logger.info("WebSocket cleaned up for video: %s", video_id)
