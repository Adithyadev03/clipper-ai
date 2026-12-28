"""Clip management, regeneration, streaming, downloading, and export API routes."""

import asyncio
import logging
import re
import zipfile
from pathlib import Path
from typing import Any

import aiofiles
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse, StreamingResponse

from backend.config import CLIPS_DIR, EXPORTS_DIR, FFMPEG_PATH, THUMBNAILS_DIR
from backend.database import (
    get_clip,
    get_clips_by_video,
    get_transcript_by_video,
    get_video,
    update_clip,
)
from backend.models import ClipMeta, ClipUpdate, ExportRequest
from backend.pipeline.audio_extractor import get_video_info
from backend.pipeline.clip_cutter import cut_clip
from backend.pipeline.hook_analyzer import analyze_hook
from backend.pipeline.metadata_generator import generate_clip_metadata
from backend.pipeline.reframer import reframe_clip
from backend.pipeline.stream_detector import detect_stream_layout
from backend.pipeline.subtitle_burner import burn_subtitles, generate_ass_subtitles

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["clips"])


def _to_clip_meta(record: dict[str, Any]) -> ClipMeta:
    """Safely convert a DB clip record dict to a ClipMeta model."""
    valid_keys = set(ClipMeta.model_fields.keys())
    filtered = {k: v for k, v in record.items() if k in valid_keys}
    return ClipMeta(**filtered)


@router.get("/videos/{video_id}/clips", response_model=list[ClipMeta])
async def list_clips_for_video(video_id: str) -> list[ClipMeta]:
    """Retrieve all clips generated for a given video."""
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )

    clips = await get_clips_by_video(video_id)
    return [_to_clip_meta(c) for c in clips]


@router.get("/clips/{clip_id}", response_model=ClipMeta)
async def get_clip_detail(clip_id: str) -> ClipMeta:
    """Get metadata for a single clip."""
    clip = await get_clip(clip_id)
    if not clip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )
    return _to_clip_meta(clip)


@router.put("/clips/{clip_id}", response_model=ClipMeta)
async def update_clip_metadata(clip_id: str, body: ClipUpdate) -> ClipMeta:
    """Update editable fields on a clip (title, subtitle preset, crop coordinates, etc.)."""
    clip = await get_clip(clip_id)
    if not clip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    update_fields = {k: v for k, v in body.model_dump().items() if v is not None}

    if "start_time" in update_fields or "end_time" in update_fields:
        st = float(update_fields.get("start_time", clip["start_time"]))
        et = float(update_fields.get("end_time", clip["end_time"]))
        if et <= st:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"end_time ({et}) must be strictly greater than start_time ({st}).",
            )
        update_fields["duration"] = round(et - st, 2)

    if update_fields:
        updated = await update_clip(clip_id, **update_fields)
    else:
        updated = clip

    return _to_clip_meta(updated if updated else clip)


@router.post("/clips/{clip_id}/analyze-hook", response_model=ClipMeta)
async def analyze_clip_hook(clip_id: str) -> ClipMeta:
    """Analyze hook ingredients (sarcasm, seriousness, tension, curiosity) for a single clip."""
    clip = await get_clip(clip_id)
    if not clip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    text = clip.get("transcript_text") or clip.get("title") or ""
    dur = float(clip.get("duration") or 30.0)
    hook_res = analyze_hook(text, duration=dur)

    updated = await update_clip(
        clip_id,
        hook_text=hook_res["hook_text"],
        hook_type=hook_res["hook_type"],
        hook_score=hook_res["hook_score"],
        sarcasm_score=hook_res["sarcasm_score"],
        seriousness_score=hook_res["seriousness_score"],
        curiosity_score=hook_res["curiosity_score"],
        tension_score=hook_res["tension_score"],
        hook_breakdown=hook_res["hook_breakdown"],
    )
    return _to_clip_meta(updated if updated else clip)


@router.post("/videos/{video_id}/reanalyze-hooks", response_model=list[ClipMeta])
async def reanalyze_video_hooks(video_id: str) -> list[ClipMeta]:
    """Re-analyze hook ingredients for all clips belonging to a video."""
    video = await get_video(video_id)
    if not video:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video '{video_id}' not found.",
        )

    clips = await get_clips_by_video(video_id)
    updated_clips = []
    for c in clips:
        text = c.get("transcript_text") or c.get("title") or ""
        dur = float(c.get("duration") or 30.0)
        hook_res = analyze_hook(text, duration=dur)
        up = await update_clip(
            c["id"],
            hook_text=hook_res["hook_text"],
            hook_type=hook_res["hook_type"],
            hook_score=hook_res["hook_score"],
            sarcasm_score=hook_res["sarcasm_score"],
            seriousness_score=hook_res["seriousness_score"],
            curiosity_score=hook_res["curiosity_score"],
            tension_score=hook_res["tension_score"],
            hook_breakdown=hook_res["hook_breakdown"],
        )
        updated_clips.append(_to_clip_meta(up if up else c))

    return updated_clips


@router.post("/clips/{clip_id}/generate-metadata")
async def generate_clip_social_metadata(clip_id: str, platform: str = "youtube") -> dict[str, Any]:
    """Generate or re-roll viral title options, descriptions, and hashtags for a clip."""
    clip = await get_clip(clip_id)
    if not clip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    meta = generate_clip_metadata(clip, platform=platform)
    updated = await update_clip(
        clip_id,
        title_options=meta["title_options"],
        hashtags=meta["hashtags"],
    )
    return {
        "clip": _to_clip_meta(updated if updated else clip),
        "metadata": meta,
    }


@router.get("/clips/{clip_id}/social-kit")
async def get_clip_social_kit(clip_id: str, platform: str = "youtube") -> dict[str, Any]:
    """Retrieve pre-formatted social packages (YouTube, TikTok, Reels) with ready-to-copy text."""
    clip = await get_clip(clip_id)
    if not clip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    meta = generate_clip_metadata(clip, platform=platform)
    return meta


@router.post("/clips/{clip_id}/regenerate", response_model=ClipMeta)
async def regenerate_clip(clip_id: str) -> ClipMeta:
    """Regenerate a single clip with updated boundaries, reframing, and subtitles."""
    clip = await get_clip(clip_id)
    if not clip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    video = await get_video(clip["video_id"])
    if not video or not video.get("path") or not Path(video["path"]).is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source video file not found on disk.",
        )

    video_path = video["path"]
    start_time = float(clip["start_time"])
    end_time = float(clip["end_time"])
    if end_time <= start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid clip boundaries: start={start_time}, end={end_time}",
        )

    await update_clip(clip_id, status="processing")

    temp_cut = CLIPS_DIR / f"temp_{clip_id}_cut.mp4"
    temp_reframe = CLIPS_DIR / f"temp_{clip_id}_reframed.mp4"
    final_output = CLIPS_DIR / f"{clip_id}.mp4"
    thumb_path = THUMBNAILS_DIR / f"thumb_{clip_id}.jpg"

    try:
        # Step 1: Cut segment
        logger.info("Regenerating clip %s: Cutting [%.2f - %.2f]", clip_id, start_time, end_time)
        await cut_clip(
            video_path=video_path,
            start_time=start_time,
            end_time=end_time,
            output_path=str(temp_cut),
        )

        # Extract word timestamps for this segment (used by both reframe and subtitles)
        transcript = await get_transcript_by_video(clip["video_id"])
        words_subset: list[Any] = []
        if transcript and "word_timestamps" in transcript:
            for w in transcript["word_timestamps"]:
                raw_start = float(w.get("start", 0.0) if isinstance(w, dict) else getattr(w, "start", 0.0))
                raw_end = float(w.get("end", 0.0) if isinstance(w, dict) else getattr(w, "end", 0.0))
                if raw_end >= start_time and raw_start <= end_time:
                    words_subset.append(w)

        # Step 2: Reframe to 9:16 vertical with YuNet neural tracking
        source_w = int(video.get("width", 0) or 0)
        source_h = int(video.get("height", 0) or 0)
        if source_w <= 0 or source_h <= 0:
            v_info = await get_video_info(video_path)
            source_w = v_info.get("width", 1920)
            source_h = v_info.get("height", 1080)

        framing_mode = clip.get("framing_mode") or "crop"
        is_gameplay = (video.get("clip_mode") == "gameplay")

        # Only use crop_x/crop_y as fixed manual overrides if user explicitly chose manual mode
        if framing_mode == "manual":
            cx = clip.get("crop_x", -1)
            cy = clip.get("crop_y", -1)
            manual_cx = cx if (cx is not None and cx >= 0) else -1
            manual_cy = cy if (cy is not None and cy >= 0) else -1
        else:
            manual_cx = -1
            manual_cy = -1

        # Detect stream layout if streamer_pip requested or auto mode
        stream_layout = None
        if framing_mode == "streamer_pip" or is_gameplay:
            try:
                loop = asyncio.get_running_loop()
                stream_layout = await loop.run_in_executor(
                    None, detect_stream_layout, video_path, 15
                )
            except Exception as sl_err:
                logger.warning("Stream layout detection during regeneration failed: %s", sl_err)

        logger.info("Regenerating clip %s: Reframing 9:16 (mode=%s, gameplay=%s)", clip_id, framing_mode, is_gameplay)
        reframed_file, final_cx, final_cy, crop_w, crop_h = await reframe_clip(
            input_path=str(temp_cut),
            output_path=str(temp_reframe),
            source_width=source_w,
            source_height=source_h,
            crop_x=manual_cx,
            crop_y=manual_cy,
            gameplay_mode=is_gameplay,
            framing_mode=framing_mode,
            words=words_subset,
            clip_start_time=start_time,
            stream_layout=stream_layout,
        )

        # Step 3: Burn subtitles

        preset = clip.get("subtitle_preset") or ("cyber_vice" if is_gameplay else "classic_white")
        pb_style = clip.get("progress_bar_style") or "smooth"
        pb_color = clip.get("progress_bar_color") or "#6366F1"
        pb_height = int(clip.get("progress_bar_height") or 10)
        censor_profanity = bool(clip.get("censor_profanity", False))
        screen_shake = bool(clip.get("screen_shake", True))
        animated_emojis = bool(clip.get("animated_emojis", True))
        sound_events = clip.get("sound_events") or []
        clip_dur = max(0.5, end_time - start_time)

        logger.info(
            "Regenerating clip %s: Burning subtitles (preset=%s, words=%d, censor=%s, emojis=%s, shake=%s, pbar=%s, color=%s)",
            clip_id,
            preset,
            len(words_subset),
            censor_profanity,
            animated_emojis,
            screen_shake,
            pb_style,
            pb_color,
        )
        ass_content = generate_ass_subtitles(
            words=words_subset,
            preset=preset,
            clip_start_time=start_time,
            censor_profanity=censor_profanity,
            sound_events=sound_events,
            animated_emojis=animated_emojis,
        )

        await burn_subtitles(
            video_path=reframed_file,
            ass_content=ass_content,
            output_path=str(final_output),
            progress_bar_style=pb_style,
            progress_bar_color=pb_color,
            progress_bar_height=pb_height,
            clip_duration=clip_dur,
            normalize_audio=True,
            screen_shake=screen_shake,
        )

        # Step 4: Generate thumbnail frame
        try:
            thumb_cmd = [
                FFMPEG_PATH,
                "-y",
                "-ss", "0.5",
                "-i", str(final_output),
                "-vframes", "1",
                "-q:v", "2",
                str(thumb_path),
            ]
            thumb_proc = await asyncio.create_subprocess_exec(
                *thumb_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await thumb_proc.communicate()
        except Exception as thumb_err:
            logger.warning("Could not extract thumbnail for clip %s: %s", clip_id, thumb_err)

        # Cleanup temporary files
        temp_cut.unlink(missing_ok=True)
        temp_reframe.unlink(missing_ok=True)

        # Update clip DB record
        updated = await update_clip(
            clip_id=clip_id,
            status="ready",
            duration=round(end_time - start_time, 2),
            crop_x=final_cx,
            crop_y=final_cy,
            crop_w=crop_w,
            crop_h=crop_h,
            output_path=str(final_output),
            thumbnail_path=str(thumb_path) if thumb_path.is_file() else "",
        )

        return _to_clip_meta(updated if updated else clip)

    except Exception as exc:
        temp_cut.unlink(missing_ok=True)
        temp_reframe.unlink(missing_ok=True)
        await update_clip(clip_id, status="error")
        logger.exception("Failed to regenerate clip %s: %s", clip_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Clip regeneration failed: {str(exc)}",
        ) from exc


@router.get("/clips/{clip_id}/download")
async def download_clip(clip_id: str) -> FileResponse:
    """Download the final clip MP4 file."""
    clip = await get_clip(clip_id)
    if not clip or not clip.get("output_path"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    out_file = Path(clip["output_path"])
    if not out_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clip video file not found on disk.",
        )

    clean_title = "".join(
        c for c in (clip.get("title") or clip_id) if c.isalnum() or c in (" ", "_", "-")
    ).strip()
    download_filename = f"{clean_title or clip_id}.mp4"

    return FileResponse(
        path=str(out_file),
        media_type="video/mp4",
        filename=download_filename,
    )


@router.get("/clips/{clip_id}/thumbnail")
async def get_clip_thumbnail(clip_id: str) -> FileResponse:
    """Return the thumbnail image for a clip."""
    clip = await get_clip(clip_id)
    if not clip or not clip.get("thumbnail_path"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thumbnail for clip '{clip_id}' not found.",
        )

    thumb_file = Path(clip["thumbnail_path"])
    if not thumb_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thumbnail file not found on disk.",
        )

    return FileResponse(
        path=str(thumb_file),
        media_type="image/jpeg",
    )


@router.get("/clips/{clip_id}/stream")
async def stream_clip(clip_id: str, request: Request) -> StreamingResponse:
    """Stream clip MP4 with HTTP Range request support for seeking in video players."""
    clip = await get_clip(clip_id)
    if not clip or not clip.get("output_path"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clip '{clip_id}' not found.",
        )

    video_file = Path(clip["output_path"])
    if not video_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clip video file not found on disk.",
        )

    file_size = video_file.stat().st_size
    range_header = request.headers.get("range")

    # If no Range header is sent, stream full file
    if not range_header:
        async def full_file_stream():
            async with aiofiles.open(video_file, mode="rb") as f:
                while chunk := await f.read(64 * 1024):
                    yield chunk

        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
            "Content-Type": "video/mp4",
        }
        return StreamingResponse(
            full_file_stream(),
            status_code=status.HTTP_200_OK,
            headers=headers,
            media_type="video/mp4",
        )

    # Parse Range header: bytes=start-end
    match = re.match(r"^bytes=(\d*)-(\d*)$", range_header.strip())
    if not match:
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
            detail="Malformed Range header.",
        )

    start_str, end_str = match.groups()
    if start_str and end_str:
        start = int(start_str)
        end = int(end_str)
    elif start_str:
        start = int(start_str)
        end = file_size - 1
    elif end_str:
        start = file_size - int(end_str)
        end = file_size - 1
    else:
        start = 0
        end = file_size - 1

    start = max(0, start)
    end = min(end, file_size - 1)

    if start > end or start >= file_size:
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            headers={"Content-Range": f"bytes */{file_size}"},
            detail="Requested range not satisfiable.",
        )

    content_length = end - start + 1

    async def range_file_stream(start_byte: int, end_byte: int):
        async with aiofiles.open(video_file, mode="rb") as f:
            await f.seek(start_byte)
            remaining = end_byte - start_byte + 1
            while remaining > 0:
                to_read = min(64 * 1024, remaining)
                data = await f.read(to_read)
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Content-Type": "video/mp4",
    }
    return StreamingResponse(
        range_file_stream(start, end),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        headers=headers,
        media_type="video/mp4",
    )


@router.post("/clips/export")
async def export_clips(request: ExportRequest) -> FileResponse:
    """Create a ZIP archive of requested clips in EXPORTS_DIR and return as download."""
    if not request.clip_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No clip IDs specified for export.",
        )

    zip_filename = f"clipper_export_{uuid.uuid4().hex[:8]}.zip"
    zip_path = EXPORTS_DIR / zip_filename

    added_files = 0
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for c_id in request.clip_ids:
            clip = await get_clip(c_id)
            if not clip or not clip.get("output_path"):
                continue

            file_path = Path(clip["output_path"])
            if not file_path.is_file():
                continue

            clean_title = "".join(
                c for c in (clip.get("title") or c_id) if c.isalnum() or c in (" ", "_", "-")
            ).strip()
            arcname = f"{clean_title or c_id}.mp4"

            zf.write(file_path, arcname=arcname)
            added_files += 1

    if added_files == 0:
        zip_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="None of the specified clips have generated video files available on disk.",
        )

    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=zip_filename,
    )
