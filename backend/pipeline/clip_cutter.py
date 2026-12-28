"""Precise video clip cutting module using FFmpeg."""

import asyncio
import inspect
import logging
import re
from pathlib import Path
from typing import Any, Callable

from backend.config import FFMPEG_PATH
from backend.pipeline.encoder import get_encoder_args

logger = logging.getLogger(__name__)


async def cut_clip(
    video_path: str,
    start_time: float,
    end_time: float,
    output_path: str,
    progress_callback: Callable[[float], Any] | None = None
) -> str:
    """Cut a segment from a video with accurate boundaries and re-encoded video/audio.

    Args:
        video_path: Absolute path to the source video.
        start_time: Start timestamp in seconds.
        end_time: End timestamp in seconds.
        output_path: Destination path for the cut clip.
        progress_callback: Optional callable accepting float progress (0-100).

    Returns:
        str: The output_path of the cut clip.

    Raises:
        FileNotFoundError: If the source video does not exist.
        ValueError: If start_time >= end_time or invalid range.
        RuntimeError: If FFmpeg execution fails or output is empty.
    """
    input_file = Path(video_path)
    if not input_file.is_file():
        raise FileNotFoundError(f"Source video not found: {video_path}")

    start_time = max(0.0, float(start_time))
    end_time = float(end_time)
    if end_time <= start_time:
        raise ValueError(f"Invalid clip boundaries: start={start_time}, end={end_time}")

    clip_duration = end_time - start_time
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    # Use fast seek (-ss before -i) with -avoid_negative_ts make_zero and GPU acceleration if available
    cmd = [
        FFMPEG_PATH,
        "-y",
        "-ss", f"{start_time:.3f}",
        "-i", str(input_file),
        "-t", f"{clip_duration:.3f}",
        *get_encoder_args(),
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-avoid_negative_ts", "make_zero",
        "-map", "0:v:0",
        "-map", "0:a:0?",
        str(out_file)
    ]

    logger.info("Cutting clip [%.2fs - %.2fs] (duration %.2fs) -> %s", start_time, end_time, clip_duration, output_path)

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"FFmpeg executable not found at '{FFMPEG_PATH}'.") from exc

    stderr_chunks: list[str] = []
    line_buffer = ""

    async def notify_progress(pct: float) -> None:
        if progress_callback is None:
            return
        clamped = max(0.0, min(100.0, float(pct)))
        try:
            if inspect.iscoroutinefunction(progress_callback):
                await progress_callback(clamped)
            else:
                progress_callback(clamped)
        except Exception as cb_err:
            logger.warning("Clip cutter progress callback error: %s", cb_err)

    assert proc.stderr is not None
    while True:
        chunk = await proc.stderr.read(1024)
        if not chunk:
            break
        text = chunk.decode("utf-8", errors="replace")
        stderr_chunks.append(text)
        line_buffer += text

        lines = re.split(r"[\r\n]+", line_buffer)
        line_buffer = lines[-1]

        for line in lines[:-1]:
            time_match = re.search(r"time=(\d{2}):(\d{2}):(\d{2}\.\d+)", line)
            if time_match and clip_duration > 0.0:
                h, m, s = time_match.groups()
                curr_seconds = int(h) * 3600 + int(m) * 60 + float(s)
                pct = (curr_seconds / clip_duration) * 100.0
                await notify_progress(pct)

    await proc.wait()
    full_stderr = "".join(stderr_chunks)

    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg cut failed (exit code {proc.returncode}): {full_stderr}")

    if not out_file.is_file() or out_file.stat().st_size == 0:
        raise RuntimeError(f"Cut clip is missing or empty: {output_path}")

    await notify_progress(100.0)
    return str(out_file)
