"""Pipeline orchestration manager coordinating all video processing stages."""

import asyncio
import logging
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from backend.config import (
    CLIPS_DIR,
    DEFAULT_CLIP_DURATION,
    FFMPEG_PATH,
    THUMBNAILS_DIR,
    TRANSCRIPTS_DIR,
)
from backend.database import (
    create_clip,
    create_transcript,
    get_transcript_by_video,
    get_video,
    update_clip,
    update_video,
)
from backend.models import ProgressUpdate
from backend.pipeline.audio_extractor import extract_audio, get_video_info
from backend.pipeline.clip_cutter import cut_clip
from backend.pipeline.moment_detector import detect_moments
from backend.pipeline.visual_detector import detect_visual_moments
from backend.pipeline.metadata_generator import generate_clip_metadata
from backend.pipeline.reframer import reframe_clip
from backend.pipeline.stream_detector import detect_stream_layout
from backend.pipeline.subtitle_burner import burn_subtitles, generate_ass_subtitles
from backend.pipeline.transcriber import transcribe_audio

logger = logging.getLogger(__name__)


class PipelineManager:
    """Manages video processing workflows and WebSocket real-time progress broadcast."""

    def __init__(self) -> None:
        self._websockets: dict[str, set[Any]] = defaultdict(set)

    def register_ws(self, video_id: str, websocket: Any) -> None:
        """Register an active WebSocket connection for a video_id."""
        self._websockets[video_id].add(websocket)
        logger.info("WebSocket registered for video %s (total: %d)", video_id, len(self._websockets[video_id]))

    def unregister_ws(self, video_id: str, websocket: Any) -> None:
        """Unregister a WebSocket connection."""
        if video_id in self._websockets:
            self._websockets[video_id].discard(websocket)
            if not self._websockets[video_id]:
                del self._websockets[video_id]
        logger.info("WebSocket unregistered for video %s", video_id)

    async def send_progress(self, video_id: str, update: ProgressUpdate) -> None:
        """Send a ProgressUpdate JSON payload to all connected WebSockets for video_id."""
        if video_id not in self._websockets:
            return

        payload = update.model_dump_json()
        dead_connections: set[Any] = set()

        for ws in self._websockets[video_id]:
            try:
                await ws.send_text(payload)
            except Exception as ws_err:
                logger.warning("Failed sending WebSocket message to client for %s: %s", video_id, ws_err)
                dead_connections.add(ws)

        for dead_ws in dead_connections:
            self.unregister_ws(video_id, dead_ws)

    async def process_video(
        self,
        video_id: str,
        mode: str = "best_overall",
        target_duration: int = DEFAULT_CLIP_DURATION,
        framing_mode: str = "crop",
        censor_profanity: bool = False,
        screen_shake: bool = True,
        animated_emojis: bool = True,
    ) -> None:
        """Execute the full 6-stage video processing pipeline.

        Stages:
            1. Extract audio & video metadata
            2. Transcribe audio with Whisper
            3. Detect viral moments
            4. Cut clip segments
            5. Reframe to 9:16 vertical
            6. Generate & burn subtitles + thumbnails
        """
        logger.info("Starting processing pipeline for video %s (mode=%s, duration=%ds)", video_id, mode, target_duration)

        try:
            # 1. Fetch & validate video from database
            video_record = await get_video(video_id)
            if not video_record:
                raise ValueError(f"Video '{video_id}' not found in database.")

            source_path = video_record.get("path", "")
            if not source_path or not Path(source_path).is_file():
                raise FileNotFoundError(f"Video file missing on filesystem: '{source_path}'")

            # 2. Mark video status as processing
            await update_video(
                video_id,
                status="processing",
                clip_mode=mode,
                target_duration=target_duration,
                error_message="",
            )

            await self.send_progress(
                video_id,
                ProgressUpdate(
                    video_id=video_id,
                    stage="initializing",
                    stage_number=0,
                    total_stages=6,
                    progress=0.0,
                    message="Initializing processing pipeline...",
                )
            )

            # ── Stage 1: Extract Audio and Video Info ─────────────────────────
            logger.info("[%s] Stage 1/6: Extracting audio and video metadata...", video_id)
            info = await get_video_info(source_path)
            await update_video(
                video_id,
                duration=info["duration"],
                width=info["width"],
                height=info["height"],
                fps=info["fps"],
                codec=info["codec"],
            )

            audio_path = str(TRANSCRIPTS_DIR / f"{video_id}.wav")

            if Path(audio_path).is_file() and Path(audio_path).stat().st_size > 0:
                logger.info("[%s] Existing audio file found, skipping extraction.", video_id)
                await self.send_progress(
                    video_id,
                    ProgressUpdate(
                        video_id=video_id,
                        stage="extract_audio",
                        stage_number=1,
                        total_stages=6,
                        progress=100.0,
                        message="Audio track ready (cached)",
                    )
                )
            else:
                async def on_audio_progress(pct: float) -> None:
                    await self.send_progress(
                        video_id,
                        ProgressUpdate(
                            video_id=video_id,
                            stage="extract_audio",
                            stage_number=1,
                            total_stages=6,
                            progress=round(pct, 1),
                            message=f"Extracting 16kHz audio ({pct:.1f}%)...",
                        )
                    )

                await extract_audio(source_path, audio_path, progress_callback=on_audio_progress)

            # ── Stage 2: Transcribe Audio ─────────────────────────────────────
            logger.info("[%s] Stage 2/6: Transcribing audio with Whisper...", video_id)

            existing_tr = await get_transcript_by_video(video_id)
            if existing_tr and existing_tr.get("full_text"):
                logger.info("[%s] Existing transcript found in database, skipping transcription.", video_id)
                full_text = existing_tr["full_text"]
                segments_dump = existing_tr.get("segments", [])
                words_dump = existing_tr.get("word_timestamps", [])
                await self.send_progress(
                    video_id,
                    ProgressUpdate(
                        video_id=video_id,
                        stage="transcribe",
                        stage_number=2,
                        total_stages=6,
                        progress=100.0,
                        message="Speech transcribed (cached)",
                    )
                )
            else:
                async def on_transcribe_progress(pct: float) -> None:
                    await self.send_progress(
                        video_id,
                        ProgressUpdate(
                            video_id=video_id,
                            stage="transcribe",
                            stage_number=2,
                            total_stages=6,
                            progress=round(pct, 1),
                            message=f"Transcribing speech with AI ({pct:.1f}%)...",
                        )
                    )

                full_text, segments, word_timestamps = await transcribe_audio(
                    audio_path,
                    progress_callback=on_transcribe_progress
                )

                transcript_id = str(uuid.uuid4())
                segments_dump = [
                    s.model_dump() if hasattr(s, "model_dump") else s
                    for s in segments
                ]
                words_dump = [
                    w.model_dump() if hasattr(w, "model_dump") else w
                    for w in word_timestamps
                ]
                await create_transcript(
                    transcript_id=transcript_id,
                    video_id=video_id,
                    full_text=full_text,
                    segments=segments_dump,
                    word_timestamps=words_dump,
                    language="en",
                )

            # ── Stage 3: Detect Moments ───────────────────────────────────────
            logger.info("[%s] Stage 3/6: Detecting moments...", video_id)

            async def on_detect_progress(pct: float) -> None:
                await self.send_progress(
                    video_id,
                    ProgressUpdate(
                        video_id=video_id,
                        stage="detect_moments",
                        stage_number=3,
                        total_stages=6,
                        progress=round(pct, 1),
                        message=f"Detecting viral moments ({pct:.1f}%)...",
                    )
                )

            # Determine whether to use Gameplay Action Engine or Speech Pipeline
            words_count = len(full_text.split()) if full_text else 0
            video_mins = max(0.1, info["duration"] / 60.0)
            wpm = words_count / video_mins
            is_gameplay = (mode == "gameplay") or (mode == "best_overall" and wpm < 15 and info["duration"] > 20)

            if is_gameplay:
                logger.info(
                    "[%s] Routing to Gameplay Action Engine (mode=%s, wpm=%.1f, duration=%.1fs)",
                    video_id,
                    mode,
                    wpm,
                    info["duration"]
                )
                moments = await detect_visual_moments(
                    video_path=source_path,
                    audio_path=audio_path,
                    target_duration=target_duration,
                    words=words_dump,
                    progress_callback=on_detect_progress,
                )
            else:
                moments = await detect_moments(
                    full_text=full_text,
                    segments=segments_dump,
                    mode=mode,
                    target_duration=target_duration,
                    video_duration=info["duration"],
                    progress_callback=on_detect_progress,
                )

            clip_count = len(moments)
            logger.info("[%s] Detected %d clips.", video_id, clip_count)

            await self.send_progress(
                video_id,
                ProgressUpdate(
                    video_id=video_id,
                    stage="detect_moments",
                    stage_number=3,
                    total_stages=6,
                    progress=100.0,
                    message=f"Identified {clip_count} compelling moments",
                    clip_count=clip_count,
                )
            )

            # Prepare clip records and temporary file references
            clip_entries: list[dict] = []
            for m in moments:
                c_id = str(uuid.uuid4())
                meta = generate_clip_metadata({
                    "transcript_text": m.transcript_text,
                    "hook_text": getattr(m, "hook_text", ""),
                    "hook_type": getattr(m, "hook_type", "Engaging Hook"),
                    "sound_events": getattr(m, "sound_events", []),
                    "action_score": getattr(m, "action_score", 8.0),
                    "entertainment_score": getattr(m, "entertainment_score", 8.0),
                    "category": m.category,
                    "title": m.title,
                })
                clip_title = meta.get("primary_title") or m.title
                clip_desc = meta.get("description") or m.description
                title_options = meta.get("title_options", [])
                hashtags = meta.get("hashtags", [])

                await create_clip(
                    clip_id=c_id,
                    video_id=video_id,
                    title=clip_title,
                    description=clip_desc,
                    transcript_text=m.transcript_text,
                    category=m.category,
                    start_time=m.start,
                    end_time=m.end,
                    score=m.score,
                    reasoning=m.reasoning,
                    hook_text=getattr(m, "hook_text", ""),
                    hook_type=getattr(m, "hook_type", "Engaging Hook"),
                    hook_score=getattr(m, "hook_score", 7.5),
                    sarcasm_score=getattr(m, "sarcasm_score", 0.0),
                    seriousness_score=getattr(m, "seriousness_score", 5.0),
                    curiosity_score=getattr(m, "curiosity_score", 5.0),
                    tension_score=getattr(m, "tension_score", 5.0),
                    hook_breakdown=getattr(m, "hook_breakdown", ""),
                    framing_mode=framing_mode,
                    censor_profanity=censor_profanity,
                    screen_shake=screen_shake,
                    animated_emojis=animated_emojis,
                    action_score=getattr(m, "action_score", 8.0),
                    entertainment_score=getattr(m, "entertainment_score", 8.0),
                    dialogue_score=getattr(m, "dialogue_score", 6.0),
                    visual_score=getattr(m, "visual_score", 8.0),
                    sound_events=getattr(m, "sound_events", []),
                    title_options=title_options,
                    hashtags=hashtags,
                )
                clip_entries.append({
                    "id": c_id,
                    "moment": m,
                    "raw_path": str(CLIPS_DIR / f"{c_id}_raw.mp4"),
                    "reframed_path": str(CLIPS_DIR / f"{c_id}_reframed.mp4"),
                    "final_path": str(CLIPS_DIR / f"{c_id}.mp4"),
                    "thumb_path": str(THUMBNAILS_DIR / f"{c_id}.jpg"),
                })

            # ── Stage 4: Cut Clips ────────────────────────────────────────────
            logger.info("[%s] Stage 4/6: Cutting %d clips...", video_id, clip_count)
            for idx, entry in enumerate(clip_entries):
                c_moment = entry["moment"]

                async def on_cut_progress(sub_pct: float) -> None:
                    overall_stage_pct = ((idx + (sub_pct / 100.0)) / clip_count) * 100.0
                    await self.send_progress(
                        video_id,
                        ProgressUpdate(
                            video_id=video_id,
                            stage="cut_clips",
                            stage_number=4,
                            total_stages=6,
                            progress=round(overall_stage_pct, 1),
                            message=f"Cutting clip {idx + 1} of {clip_count}...",
                            clip_count=clip_count,
                            current_clip=idx + 1,
                        )
                    )

                await cut_clip(
                    video_path=source_path,
                    start_time=c_moment.start,
                    end_time=c_moment.end,
                    output_path=entry["raw_path"],
                    progress_callback=on_cut_progress,
                )

            # ── Stage 5: Reframe to 9:16 Vertical ─────────────────────────────
            logger.info("[%s] Stage 5/6: Reframing clips to 9:16 vertical...", video_id)

            # Auto-detect stream layout (gameplay vs streaming vs podcast)
            stream_layout = None
            try:
                loop = asyncio.get_running_loop()
                stream_layout = await loop.run_in_executor(
                    None, detect_stream_layout, source_path, 20
                )
                logger.info("[%s] Video layout detected: %s (confidence=%.2f)", video_id, stream_layout.get("layout"), stream_layout.get("confidence", 0.0))
            except Exception as sl_err:
                logger.warning("[%s] Stream layout detection failed, falling back to default: %s", video_id, sl_err)

            # If video is detected as a streamer clip and user didn't force a specific framing mode
            auto_framing_mode = framing_mode
            if stream_layout and stream_layout.get("layout") == "streaming" and framing_mode == "crop":
                auto_framing_mode = "streamer_pip"
                logger.info("[%s] Auto-promoting framing_mode to 'streamer_pip'", video_id)

            for idx, entry in enumerate(clip_entries):
                c_id = entry["id"]

                async def on_reframe_progress(sub_pct: float) -> None:
                    overall_stage_pct = ((idx + (sub_pct / 100.0)) / clip_count) * 100.0
                    await self.send_progress(
                        video_id,
                        ProgressUpdate(
                            video_id=video_id,
                            stage="reframe",
                            stage_number=5,
                            total_stages=6,
                            progress=round(overall_stage_pct, 1),
                            message=f"Reframing clip {idx + 1} of {clip_count} to 9:16...",
                            clip_count=clip_count,
                            current_clip=idx + 1,
                        )
                    )

                c_moment = entry["moment"]
                clip_words = [
                    w for w in words_dump
                    if float(w.get("start", 0.0)) >= (c_moment.start - 0.5)
                    and float(w.get("end", 0.0)) <= (c_moment.end + 0.5)
                ]

                _, crop_x, crop_y, crop_w, crop_h = await reframe_clip(
                    input_path=entry["raw_path"],
                    output_path=entry["reframed_path"],
                    source_width=info["width"],
                    source_height=info["height"],
                    gameplay_mode=is_gameplay,
                    framing_mode=auto_framing_mode,
                    words=clip_words,
                    clip_start_time=c_moment.start,
                    progress_callback=on_reframe_progress,
                    stream_layout=stream_layout,
                )

                await update_clip(
                    c_id,
                    crop_x=crop_x,
                    crop_y=crop_y,
                    crop_w=crop_w,
                    crop_h=crop_h,
                    framing_mode=auto_framing_mode,
                )

                # Clean up raw intermediate cut
                Path(entry["raw_path"]).unlink(missing_ok=True)

            # ── Stage 6: Burn Subtitles & Generate Thumbnails ─────────────────
            logger.info("[%s] Stage 6/6: Generating captions & burning subtitles...", video_id)
            for idx, entry in enumerate(clip_entries):
                c_id = entry["id"]
                c_moment = entry["moment"]

                # Extract relevant word timestamps for this clip segment
                clip_words = [
                    w for w in words_dump
                    if float(w.get("start", 0.0)) >= (c_moment.start - 0.5)
                    and float(w.get("end", 0.0)) <= (c_moment.end + 0.5)
                ]

                # Generate styled ASS subtitles (Vice City aesthetic for GTA / Gameplay)
                sub_preset = "cyber_vice" if is_gameplay else "classic_white"
                ass_content = generate_ass_subtitles(
                    words=clip_words,
                    preset=sub_preset,
                    clip_start_time=c_moment.start,
                    censor_profanity=censor_profanity,
                    sound_events=getattr(c_moment, "sound_events", []),
                    animated_emojis=animated_emojis,
                )

                async def on_burn_progress(sub_pct: float) -> None:
                    overall_stage_pct = ((idx + (sub_pct / 100.0)) / clip_count) * 100.0
                    await self.send_progress(
                        video_id,
                        ProgressUpdate(
                            video_id=video_id,
                            stage="burn_subtitles",
                            stage_number=6,
                            total_stages=6,
                            progress=round(overall_stage_pct, 1),
                            message=f"Burning subtitles for clip {idx + 1} of {clip_count}...",
                            clip_count=clip_count,
                            current_clip=idx + 1,
                        )
                    )

                clip_dur = max(0.5, c_moment.end - c_moment.start)
                await burn_subtitles(
                    video_path=entry["reframed_path"],
                    ass_content=ass_content,
                    output_path=entry["final_path"],
                    progress_callback=on_burn_progress,
                    progress_bar_style="smooth",
                    progress_bar_color="#6366F1",
                    progress_bar_height=10,
                    clip_duration=clip_dur,
                    normalize_audio=True,
                    screen_shake=screen_shake,
                )

                # Generate thumbnail using FFmpeg at 1.0s (or clip midpoint)
                thumb_sec = min(1.0, max(0.1, clip_dur / 2.0))
                thumb_cmd = [
                    FFMPEG_PATH,
                    "-y",
                    "-ss", f"{thumb_sec:.2f}",
                    "-i", entry["final_path"],
                    "-vframes", "1",
                    "-q:v", "2",
                    entry["thumb_path"],
                ]
                try:
                    thumb_proc = await asyncio.create_subprocess_exec(
                        *thumb_cmd,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    await thumb_proc.communicate()
                except Exception as thumb_err:
                    logger.warning("Failed to extract thumbnail for clip %s: %s", c_id, thumb_err)

                # Update clip database record to 'ready'
                await update_clip(
                    c_id,
                    status="ready",
                    output_path=entry["final_path"],
                    thumbnail_path=entry["thumb_path"],
                )

                # Clean up reframed intermediate file
                Path(entry["reframed_path"]).unlink(missing_ok=True)

            # ── Complete Pipeline ─────────────────────────────────────────────
            await update_video(video_id, status="completed")
            await self.send_progress(
                video_id,
                ProgressUpdate(
                    video_id=video_id,
                    stage="completed",
                    stage_number=6,
                    total_stages=6,
                    progress=100.0,
                    message=f"Processing complete! {clip_count} clips are ready.",
                    clip_count=clip_count,
                    current_clip=clip_count,
                )
            )
            logger.info("Pipeline processing completed successfully for video %s", video_id)

        except Exception as err:
            err_msg = str(err).strip() or f"{type(err).__name__}"
            logger.exception("Processing failed for video %s: %s", video_id, err_msg)
            await update_video(video_id, status="error", error_message=err_msg)
            await self.send_progress(
                video_id,
                ProgressUpdate(
                    video_id=video_id,
                    stage="error",
                    stage_number=0,
                    total_stages=6,
                    progress=0.0,
                    message=f"Processing failed: {err_msg}",
                    error=err_msg,
                )
            )


# Singleton instance for application-wide use
pipeline_manager = PipelineManager()
