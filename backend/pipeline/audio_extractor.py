"""Audio extraction and video metadata inspection module using FFmpeg and FFprobe."""

import asyncio
import inspect
import json
import logging
import re
from pathlib import Path
from typing import Any, Callable

from backend.config import FFMPEG_PATH, FFPROBE_PATH

logger = logging.getLogger(__name__)


async def get_video_info(video_path: str) -> dict[str, Any]:
    """Inspect video file using ffprobe and return metadata.

    Returns:
        dict: {
            "duration": float,
            "width": int,
            "height": int,
            "fps": float,
            "codec": str
        }
    Raises:
        FileNotFoundError: If the video file does not exist.
        ValueError: If the file is corrupt or has no video stream.
        RuntimeError: If ffprobe execution fails.
    """
    path = Path(video_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cmd = [
        FFPROBE_PATH,
        "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration",
        "-of", "json",
        str(path)
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await proc.communicate()
    except FileNotFoundError as exc:
        raise RuntimeError(f"FFprobe executable not found at '{FFPROBE_PATH}'. Ensure FFmpeg is installed.") from exc

    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="replace")
        if "Invalid data found" in err_msg or "could not find codec parameters" in err_msg:
            raise ValueError(f"Corrupt or unreadable video file: {video_path}")
        raise RuntimeError(f"FFprobe failed (exit code {proc.returncode}): {err_msg}")

    try:
        data = json.loads(stdout.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to parse ffprobe output for {video_path}: {exc}") from exc

    streams = data.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise ValueError(f"No video stream found in file: {video_path}")

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    codec = video_stream.get("codec_name", "")

    # Calculate FPS from r_frame_rate or avg_frame_rate
    rate_str = video_stream.get("r_frame_rate") or video_stream.get("avg_frame_rate") or "0/1"
    fps = 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            den_f = float(den)
            if den_f > 0:
                fps = float(num) / den_f
        except ValueError:
            fps = 0.0
    else:
        try:
            fps = float(rate_str)
        except ValueError:
            fps = 0.0

    # Duration from format or stream
    duration_str = (
        data.get("format", {}).get("duration")
        or video_stream.get("duration")
        or "0"
    )
    try:
        duration = float(duration_str)
    except ValueError:
        duration = 0.0

    return {
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 2),
        "codec": codec,
    }


async def extract_audio(
    video_path: str,
    output_path: str,
    progress_callback: Callable[[float], Any] | None = None
) -> str:
    """Extract audio from video using FFmpeg as 16kHz mono WAV for Whisper.

    Args:
        video_path: Absolute path to the source video file.
        output_path: Absolute path where the extracted WAV file will be saved.
        progress_callback: Optional callable (async or sync) accepting float (0-100).

    Returns:
        str: The output_path of the extracted audio file.

    Raises:
        FileNotFoundError: If the source video does not exist.
        ValueError: If the video has no audio stream or is corrupt.
        RuntimeError: If FFmpeg fails or output file is empty.
    """
    input_file = Path(video_path)
    if not input_file.is_file():
        raise FileNotFoundError(f"Source video file not found: {video_path}")

    # Check for audio stream existence first using ffprobe
    probe_cmd = [
        FFPROBE_PATH,
        "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=codec_type,codec_name",
        "-of", "json",
        str(input_file)
    ]
    try:
        probe_proc = await asyncio.create_subprocess_exec(
            *probe_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        p_stdout, p_stderr = await probe_proc.communicate()
    except FileNotFoundError as exc:
        raise RuntimeError(f"FFprobe executable not found at '{FFPROBE_PATH}'.") from exc

    if probe_proc.returncode != 0:
        err_msg = p_stderr.decode("utf-8", errors="replace")
        if "Invalid data found" in err_msg:
            raise ValueError(f"Corrupt or invalid video file: {video_path}")
        raise RuntimeError(f"FFprobe audio check failed: {err_msg}")

    try:
        probe_data = json.loads(p_stdout.decode("utf-8"))
        audio_streams = probe_data.get("streams", [])
        if not audio_streams:
            raise ValueError(f"No audio stream found in video file: {video_path}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to inspect audio stream in {video_path}: {exc}") from exc

    # Ensure target directory exists
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    # 16kHz mono 16-bit PCM WAV for Whisper
    cmd = [
        FFMPEG_PATH,
        "-y",
        "-i", str(input_file),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        str(out_file)
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"FFmpeg executable not found at '{FFMPEG_PATH}'.") from exc

    total_duration: float = 0.0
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
            logger.warning("Audio extraction progress callback error: %s", cb_err)

    # Parse stderr stream for duration and time lines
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
            if total_duration <= 0.0:
                dur_match = re.search(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}\.\d+)", line)
                if dur_match:
                    h, m, s = dur_match.groups()
                    total_duration = int(h) * 3600 + int(m) * 60 + float(s)

            time_match = re.search(r"time=(\d{2}):(\d{2}):(\d{2}\.\d+)", line)
            if time_match and total_duration > 0.0:
                h, m, s = time_match.groups()
                curr_seconds = int(h) * 3600 + int(m) * 60 + float(s)
                pct = (curr_seconds / total_duration) * 100.0
                await notify_progress(pct)

    await proc.wait()
    full_stderr = "".join(stderr_chunks)

    if proc.returncode != 0:
        if "does not contain any stream" in full_stderr or "Output file #0 does not contain any stream" in full_stderr:
            raise ValueError(f"No audio stream found in {video_path}")
        if "Invalid data found" in full_stderr:
            raise ValueError(f"Corrupt or invalid media data in {video_path}")
        raise RuntimeError(f"FFmpeg audio extraction failed (exit code {proc.returncode}): {full_stderr}")

    if not out_file.exists() or out_file.stat().st_size == 0:
        raise RuntimeError(f"Extracted audio file is missing or zero bytes: {output_path}")

    await notify_progress(100.0)
    return str(out_file)
