"""ASS subtitle generation and burning module using FFmpeg."""

import asyncio
import inspect
import logging
import re
import uuid
from pathlib import Path
from typing import Any, Callable

import cv2

from backend.config import FFMPEG_PATH, OUTPUT_HEIGHT, OUTPUT_WIDTH
from backend.models import WordTimestamp
from backend.pipeline.encoder import detect_best_encoder, get_encoder_args

logger = logging.getLogger(__name__)

# Preset style definitions for Advanced SubStation Alpha (ASS) format
# ASS Colors: &HAABBGGRR (Hex)
# PrimaryColour, SecondaryColour, OutlineColour, BackColour
PRESET_STYLES = {
    "classic_white": {
        "Fontname": "Arial",
        "Fontsize": 48,
        "PrimaryColour": "&H00FFFFFF",  # Opaque White
        "SecondaryColour": "&H000000FF",
        "OutlineColour": "&H00000000",  # Opaque Black
        "BackColour": "&H00000000",
        "Bold": -1,
        "Italic": 0,
        "BorderStyle": 1,
        "Outline": 3,
        "Shadow": 0,
        "Alignment": 2,  # Bottom-Center
        "MarginV": 150,
    },
    "bold_viral": {
        "Fontname": "Arial",
        "Fontsize": 58,
        "PrimaryColour": "&H0000FFFF",  # Opaque Yellow (BGR: B=00, G=FF, R=FF)
        "SecondaryColour": "&H00FFFFFF",
        "OutlineColour": "&H00000000",  # Opaque Black
        "BackColour": "&H80000000",
        "Bold": -1,
        "Italic": 0,
        "BorderStyle": 1,
        "Outline": 4,
        "Shadow": 2,
        "Alignment": 5,  # Center screen
        "MarginV": 0,
    },
    "minimal_clean": {
        "Fontname": "Arial",
        "Fontsize": 40,
        "PrimaryColour": "&H00FFFFFF",  # Opaque White
        "SecondaryColour": "&H000000FF",
        "OutlineColour": "&H00222222",  # Subtle dark grey
        "BackColour": "&H80000000",
        "Bold": 0,
        "Italic": 0,
        "BorderStyle": 1,
        "Outline": 1,
        "Shadow": 2,
        "Alignment": 2,  # Bottom-Center
        "MarginV": 130,
    },
    "highlighted_words": {
        "Fontname": "Arial",
        "Fontsize": 48,
        "PrimaryColour": "&H00FFFFFF",  # White with yellow word overrides
        "SecondaryColour": "&H000000FF",
        "OutlineColour": "&H00000000",  # Opaque Black
        "BackColour": "&H00000000",
        "Bold": -1,
        "Italic": 0,
        "BorderStyle": 1,
        "Outline": 3,
        "Shadow": 0,
        "Alignment": 2,  # Bottom-Center
        "MarginV": 150,
    },
    "podcast_style": {
        "Fontname": "Arial",
        "Fontsize": 44,
        "PrimaryColour": "&H00FFFFFF",  # Opaque White
        "SecondaryColour": "&H000000FF",
        "OutlineColour": "&H00000000",
        "BackColour": "&H80000000",  # Dark semi-transparent box
        "Bold": 0,
        "Italic": 0,
        "BorderStyle": 3,  # Opaque/semi-transparent background box
        "Outline": 2,
        "Shadow": 0,
        "Alignment": 2,  # Bottom-Center
        "MarginV": 150,
    },
    "cyber_vice": {
        "Fontname": "Arial",
        "Fontsize": 56,
        "PrimaryColour": "&H00FFFF00",  # Electric Cyan (GTA Vice City Neon)
        "SecondaryColour": "&H00FF00FF",  # Hot Magenta
        "OutlineColour": "&H004A004A",  # Deep Neon Violet/Purple Outline
        "BackColour": "&H90000000",
        "Bold": -1,
        "Italic": -1,
        "BorderStyle": 1,
        "Outline": 4,
        "Shadow": 2,
        "Alignment": 2,  # Bottom-Center
        "MarginV": 160,
    },
}

PROFANITY_PATTERNS = [
    (re.compile(r"\b(fuck(?:ing|ed|er|s)?)\b", re.IGNORECASE), lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1)),
    (re.compile(r"\b(shit(?:ting|ty|s)?)\b", re.IGNORECASE), lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1)),
    (re.compile(r"\b(bitch(?:es|ing)?)\b", re.IGNORECASE), lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1)),
    (re.compile(r"\b(asshole|bastard|dickhead|motherfucker|bullshit)\b", re.IGNORECASE), lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1)),
    (re.compile(r"\b(pussy|cunt|cock|dick)\b", re.IGNORECASE), lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1)),
    (re.compile(r"\b(damn|dammit)\b", re.IGNORECASE), lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1)),
]


def censor_text(text: str) -> str:
    """Mask vulgar words with asterisks while keeping the first character."""
    censored = text
    for pattern, repl in PROFANITY_PATTERNS:
        censored = pattern.sub(repl, censored)
    return censored


def _format_ass_time(seconds: float) -> str:
    """Format seconds as ASS timestamp: H:MM:SS.cc"""
    sec = max(0.0, float(seconds))
    hours = int(sec // 3600)
    minutes = int((sec % 3600) // 60)
    rem_seconds = sec % 60
    return f"{hours}:{minutes:02d}:{rem_seconds:05.2f}"


def _get_word_val(w: Any, key: str, default: Any = None) -> Any:
    """Extract attribute from WordTimestamp model or dict."""
    if isinstance(w, dict):
        return w.get(key, default)
    return getattr(w, key, default)


def generate_ass_subtitles(
    words: list[WordTimestamp] | list[dict],
    preset: str = "classic_white",
    clip_start_time: float = 0.0,
    video_width: int = OUTPUT_WIDTH,
    video_height: int = OUTPUT_HEIGHT,
    censor_profanity: bool = False,
    sound_events: list[str] | None = None,
    animated_emojis: bool = True,
) -> str:
    """Generate ASS subtitle content from word timestamps with styled presets.

    Args:
        words: List of WordTimestamp objects or dicts.
        preset: Subtitle preset name ('classic_white', 'bold_viral', 'minimal_clean',
                'highlighted_words', 'podcast_style', 'cyber_vice').
        clip_start_time: Start timestamp of the clip in the original video.
        video_width: Video width for PlayResX (default 1080).
        video_height: Video height for PlayResY (default 1920).
        censor_profanity: Mask vulgar words with asterisks if True.
        sound_events: Optional sound event tags (e.g. ['Explosion', 'Police Siren']).
        animated_emojis: Automatically detect keywords and inject animated emojis.

    Returns:
        str: Valid ASS format subtitle script.
    """
    style_cfg = PRESET_STYLES.get(preset, PRESET_STYLES["classic_white"])

    # Adjust timestamps relative to clip start and filter out words before start
    adjusted_words = []
    for w in words:
        raw_start = float(_get_word_val(w, "start", 0.0))
        raw_end = float(_get_word_val(w, "end", 0.0))
        word_text = str(_get_word_val(w, "word", "")).strip()

        if not word_text:
            continue

        if censor_profanity:
            word_text = censor_text(word_text)

        rel_start = max(0.0, raw_start - clip_start_time)
        rel_end = max(0.0, raw_end - clip_start_time)

        if rel_end > 0.05:
            adjusted_words.append({
                "word": word_text,
                "start": round(rel_start, 2),
                "end": round(rel_end, 2),
            })

    adjusted_words.sort(key=lambda x: x["start"])

    # Annotate with animated emojis if enabled
    if animated_emojis and adjusted_words:
        from backend.pipeline.emoji_engine import annotate_words_with_emojis
        adjusted_words = annotate_words_with_emojis(adjusted_words)

    # Group words into subtitle dialogue events (max ~6-8 words per line, max 2 lines per event)
    events: list[dict] = []
    if adjusted_words:
        current_group: list[dict] = []
        last_end = 0.0

        for w in adjusted_words:
            # Break group if pause > 0.6s or group has reached ~12 words
            is_pause = current_group and (w["start"] - last_end > 0.6)
            is_full = len(current_group) >= 12

            if (is_pause or is_full) and current_group:
                events.append({
                    "start": current_group[0]["start"],
                    "end": max(current_group[-1]["end"], current_group[0]["start"] + 0.8),
                    "words": current_group,
                })
                current_group = []

            current_group.append(w)
            last_end = w["end"]

        if current_group:
            events.append({
                "start": current_group[0]["start"],
                "end": max(current_group[-1]["end"], current_group[0]["start"] + 0.8),
                "words": current_group,
            })

    # Color highlights definition
    hi_color = "&H00FFFF&" if preset in ("highlighted_words", "cyber_vice", "bold_viral") else "&H00D7FF&"
    base_color = "&HFFFFFF&"

    from backend.pipeline.emoji_engine import format_ass_word_with_emoji

    def format_single_word(w: dict) -> str:
        wt = w["word"]
        emoji = w.get("emoji") if animated_emojis else None
        is_hi = (preset == "highlighted_words" and (len(wt) >= 5 or wt.isupper() or wt.endswith(("!", "?")))) or bool(emoji)
        return format_ass_word_with_emoji(
            word_text=wt,
            emoji=emoji,
            is_highlighted=is_hi,
            highlight_color=hi_color,
            base_color=base_color,
            font_name=style_cfg["Fontname"]
        )

    # Build ASS dialogue lines
    dialogue_lines: list[str] = []
    for ev in events:
        ev_words = ev["words"]
        start_str = _format_ass_time(ev["start"])
        end_str = _format_ass_time(ev["end"])

        # Format text with line breaks (max 6 words per line, max 2 lines)
        if len(ev_words) <= 6:
            dialogue_text = " ".join(format_single_word(w) for w in ev_words)
        else:
            mid = (len(ev_words) + 1) // 2
            line1 = " ".join(format_single_word(w) for w in ev_words[:mid])
            line2 = " ".join(format_single_word(w) for w in ev_words[mid:mid + 6])
            dialogue_text = f"{line1}\\N{line2}"

        dialogue_lines.append(
            f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{dialogue_text}"
        )

    # If sound events are detected (e.g. Explosion, Siren, Screech) and dialogue is sparse, render action badge
    if sound_events and (not adjusted_words or len(adjusted_words) < 5):
        event_tag = "  ".join(f"[{se}]" for se in sound_events[:2])
        dialogue_lines.insert(
            0,
            f"Dialogue: 0,0:00:00.60,0:00:03.40,Default,,0,0,0,,{{\\b1\\fs52\\c&H00FFFF&}}{event_tag}"
        )

    # Construct the full ASS document
    ass_template = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{style_cfg['Fontname']},{style_cfg['Fontsize']},{style_cfg['PrimaryColour']},{style_cfg['SecondaryColour']},{style_cfg['OutlineColour']},{style_cfg['BackColour']},{style_cfg['Bold']},{style_cfg['Italic']},0,0,100,100,0,0,{style_cfg['BorderStyle']},{style_cfg['Outline']},{style_cfg['Shadow']},{style_cfg['Alignment']},20,20,{style_cfg['MarginV']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(dialogue_lines) + "\n"

    return ass_template


def build_progress_bar_filter(
    style: str = "smooth",
    color: str = "#6366F1",
    height: int = 10,
    clip_duration: float = 0.0,
    width: int = 1080,
    margin_bottom: int = 18,
) -> str:
    """Build FFmpeg drawbox filter chain for animated progress bar or segmented dots.

    Args:
        style: "smooth" (continuous animated line), "dots" (10 discrete segments), or "none"
        color: Hex color string (e.g. "#6366F1")
        height: Bar thickness in pixels
        clip_duration: Duration of clip in seconds
        width: Video width (default 1080)
        margin_bottom: Distance from bottom edge in pixels

    Returns:
        Comma-separated FFmpeg video filter string, or empty string if disabled.
    """
    if not style or style.lower() in ("none", "off", "false") or clip_duration <= 0.0:
        return ""

    # Clean and format color for FFmpeg drawbox (0xRRGGBB)
    clean_color = color.strip().lstrip("#")
    if len(clean_color) == 6:
        color_hex = f"0x{clean_color.upper()}"
    else:
        color_hex = "0x6366F1"

    bar_h = max(4, min(28, int(height)))
    dur = max(0.5, float(clip_duration))

    if style.lower() == "dots":
        # 10 discrete segment pills evenly distributed across the bottom
        num_dots = 10
        total_w = int(width * 0.90)  # 90% of screen width (e.g., 972px)
        start_x = (width - total_w) // 2
        gap = 12
        dot_w = (total_w - (num_dots - 1) * gap) // num_dots

        filters = []
        # Step 1: Draw translucent dark background pill track
        for i in range(num_dots):
            dx = start_x + i * (dot_w + gap)
            filters.append(
                f"drawbox=x={dx}:y=ih-{margin_bottom}:w={dot_w}:h={bar_h}:color=black@0.45:t=fill"
            )

        # Step 2: Draw active colored illuminated pills enabled sequentially
        for i in range(num_dots):
            dx = start_x + i * (dot_w + gap)
            thresh = round(i * (dur / num_dots), 2)
            filters.append(
                f"drawbox=x={dx}:y=ih-{margin_bottom}:w={dot_w}:h={bar_h}:color={color_hex}@0.95:t=fill:enable='gte(t\\,{thresh})'"
            )
        return ",".join(filters)

    else:
        # Default "smooth": Continuous sleek animated bar
        # 1) Background translucent track
        track = f"drawbox=x=0:y=ih-{margin_bottom}:w=iw:h={bar_h}:color=black@0.45:t=fill"
        # 2) Smooth animated fill from left to right
        fill = f"drawbox=x=0:y=ih-{margin_bottom}:w='iw*min(1\\,t/{dur:.2f})':h={bar_h}:color={color_hex}@0.95:t=fill"
        return f"{track},{fill}"


async def burn_subtitles(
    video_path: str,
    ass_content: str,
    output_path: str,
    progress_callback: Callable[[float], Any] | None = None,
    progress_bar_style: str = "smooth",
    progress_bar_color: str = "#6366F1",
    progress_bar_height: int = 10,
    clip_duration: float = 0.0,
    normalize_audio: bool = True,
    screen_shake: bool = True,
    impact_timestamps: list[float] | None = None,
) -> str:
    """Burn ASS subtitles directly into video clip using FFmpeg, with optional animated progress bar and screen shake.

    Args:
        video_path: Absolute path to the source video clip.
        ass_content: Complete ASS subtitle script text.
        output_path: Destination path for the subtitled clip.
        progress_callback: Optional callable accepting float progress (0-100).
        progress_bar_style: "smooth", "dots", or "none".
        progress_bar_color: Hex color string.
        progress_bar_height: Height of progress bar in pixels.
        clip_duration: Duration of clip in seconds.
        normalize_audio: Apply EBU R128 loudness normalization for YouTube Shorts/Reels.
        screen_shake: Apply dynamic camera punch and sine shake on explosions/gunshots.
        impact_timestamps: Relative timestamps in seconds for shake impacts (auto-detected if None).

    Returns:
        str: The output_path of the subtitled video.

    Raises:
        FileNotFoundError: If input video is not found.
        RuntimeError: If FFmpeg burning fails.
    """
    input_file = Path(video_path)
    if not input_file.is_file():
        raise FileNotFoundError(f"Source video for subtitle burn not found: {video_path}")

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    # Determine clip duration if not provided
    if clip_duration <= 0.0:
        try:
            cap = cv2.VideoCapture(str(input_file))
            fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
            total_f = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1
            clip_duration = total_f / fps
            cap.release()
        except Exception:
            clip_duration = 30.0

    # Save ASS content to temporary file in the same directory as output
    temp_ass_path = out_file.parent / f"temp_{uuid.uuid4().hex[:8]}.ass"
    temp_ass_path.write_text(ass_content, encoding="utf-8")

    try:
        # Format Windows path for FFmpeg filtergraph:
        # Convert backslashes to forward slashes and escape colon (e.g. C\:/path/to/sub.ass)
        posix_path = temp_ass_path.resolve().as_posix()
        escaped_ass = posix_path.replace(":", r"\:")

        # Build composite video filter chain: [screen shake, progress bar, subtitles]
        vf_parts: list[str] = []

        # 1. Screen Shake & Impact Punch (video shakes underneath, keeping subtitles and UI steady)
        if screen_shake:
            try:
                from backend.pipeline.impact_detector import detect_clip_impacts, build_screen_shake_filter
                if impact_timestamps is None:
                    loop = asyncio.get_running_loop()
                    impact_timestamps = await loop.run_in_executor(None, detect_clip_impacts, str(input_file))

                if impact_timestamps:
                    shake_filter = build_screen_shake_filter(
                        impact_timestamps=impact_timestamps,
                        intensity=1.0,
                        width=OUTPUT_WIDTH,
                        height=OUTPUT_HEIGHT
                    )
                    if shake_filter:
                        vf_parts.append(shake_filter)
            except Exception as shake_err:
                logger.warning("Could not apply screen shake to %s: %s", input_file.name, shake_err)

        # 2. Progress Bar
        pb_filter = build_progress_bar_filter(
            style=progress_bar_style,
            color=progress_bar_color,
            height=progress_bar_height,
            clip_duration=clip_duration,
        )
        if pb_filter:
            vf_parts.append(pb_filter)

        # 3. ASS Subtitles
        vf_parts.append(f"ass='{escaped_ass}'")

        encoder_name = detect_best_encoder()
        enc_args = get_encoder_args(encoder_name)
        if encoder_name == "h264_qsv":
            vf_parts.append("format=nv12")

        vf_combined = ",".join(vf_parts)

        # Audio balancing with EBU R128 Loudnorm for YouTube Shorts / Reels standard
        if normalize_audio:
            audio_args = [
                "-af", "loudnorm=I=-14:LRA=11:TP=-1.5",
                "-c:a", "aac",
                "-b:a", "192k",
                "-ar", "44100"
            ]
        else:
            audio_args = ["-c:a", "copy"]

        cmd = [
            FFMPEG_PATH,
            "-y",
            "-i", str(input_file),
            "-vf", vf_combined,
            *enc_args,
            *audio_args,
            str(out_file)
        ]

        logger.info(
            "Burning subtitles and progress bar into %s (style=%s, color=%s)",
            output_path,
            progress_bar_style,
            progress_bar_color
        )

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        stderr_chunks: list[str] = []
        line_buffer = ""
        total_duration = 0.0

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
                logger.warning("Burn subtitles progress callback error: %s", cb_err)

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

        # Fallback to subtitles filter if ass filter is not recognized
        if proc.returncode != 0 and "No such filter: 'ass'" in full_stderr:
            logger.warning("'ass' filter not found, attempting fallback with 'subtitles' filter...")
            fb_vf = f"{pb_filter + ',' if pb_filter else ''}subtitles='{escaped_ass}'"
            fallback_cmd = [
                FFMPEG_PATH,
                "-y",
                "-i", str(input_file),
                "-vf", fb_vf,
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                str(out_file)
            ]
            fb_proc = await asyncio.create_subprocess_exec(
                *fallback_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            _, fb_stderr = await fb_proc.communicate()
            if fb_proc.returncode != 0:
                raise RuntimeError(
                    f"FFmpeg subtitle burning fallback failed (exit code {fb_proc.returncode}): "
                    f"{fb_stderr.decode('utf-8', errors='replace')}"
                )
        elif proc.returncode != 0:
            raise RuntimeError(f"FFmpeg subtitle burn failed (exit code {proc.returncode}): {full_stderr}")

        if not out_file.is_file() or out_file.stat().st_size == 0:
            raise RuntimeError(f"Burned clip is missing or empty: {output_path}")

        await notify_progress(100.0)
        return str(out_file)

    finally:
        # Clean up temporary ASS file
        if temp_ass_path.exists():
            try:
                temp_ass_path.unlink()
            except Exception as clean_err:
                logger.warning("Failed to remove temp ASS file %s: %s", temp_ass_path, clean_err)
