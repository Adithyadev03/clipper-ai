# Monkey-patch av.open for compatibility between PyAV 14+ and faster-whisper
try:
    import av
    _orig_av_open = av.open

    def _compat_av_open(*args, **kwargs):
        kwargs.pop("metadata_errors", None)
        return _orig_av_open(*args, **kwargs)

    av.open = _compat_av_open
except Exception as _patch_err:
    pass

import asyncio
import inspect
import logging
from pathlib import Path
from typing import Any, Callable

from faster_whisper import WhisperModel

from backend.config import WHISPER_COMPUTE_TYPE, WHISPER_DEVICE, WHISPER_MODEL
from backend.models import TranscriptSegment, WordTimestamp

logger = logging.getLogger(__name__)

# Cached WhisperModel instance
_cached_model: WhisperModel | None = None
_cached_params: tuple[str, str, str] | None = None


def get_whisper_model() -> WhisperModel:
    """Return a cached or newly initialized WhisperModel instance."""
    global _cached_model, _cached_params
    current_params = (WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE)
    if _cached_model is None or _cached_params != current_params:
        logger.info(
            "Initializing WhisperModel: model=%s, device=%s, compute_type=%s",
            WHISPER_MODEL,
            WHISPER_DEVICE,
            WHISPER_COMPUTE_TYPE,
        )
        _cached_model = WhisperModel(
            model_size_or_path=WHISPER_MODEL,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
        )
        _cached_params = current_params
    return _cached_model


def _run_transcription_sync(
    audio_file: str,
    progress_sync_cb: Callable[[float], None] | None
) -> tuple[str, list[TranscriptSegment], list[WordTimestamp]]:
    """Synchronously transcribe audio in segments with word-level timestamps."""
    model = get_whisper_model()

    logger.info("Starting Whisper transcription on '%s'...", audio_file)
    segments_gen, info = model.transcribe(
        audio_file,
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),
    )

    total_duration = float(info.duration) if info and info.duration else 0.0
    segments_list: list[TranscriptSegment] = []
    all_words: list[WordTimestamp] = []
    full_text_parts: list[str] = []

    for idx, seg in enumerate(segments_gen):
        seg_words: list[WordTimestamp] = []
        if getattr(seg, "words", None):
            for w in seg.words:
                cleaned_word = w.word.strip()
                if cleaned_word:
                    prob = getattr(w, "probability", 1.0)
                    prob_val = float(prob) if prob is not None else 1.0
                    wt = WordTimestamp(
                        word=cleaned_word,
                        start=round(float(w.start), 3),
                        end=round(float(w.end), 3),
                        confidence=round(prob_val, 3),
                    )
                    seg_words.append(wt)
                    all_words.append(wt)

        seg_text = seg.text.strip()
        t_seg = TranscriptSegment(
            id=idx,
            start=round(float(seg.start), 3),
            end=round(float(seg.end), 3),
            text=seg_text,
            words=seg_words,
        )
        segments_list.append(t_seg)
        if seg_text:
            full_text_parts.append(seg_text)

        if total_duration > 0 and progress_sync_cb:
            pct = min(99.0, (seg.end / total_duration) * 100.0)
            progress_sync_cb(round(pct, 2))

    full_text = " ".join(full_text_parts)
    if progress_sync_cb:
        progress_sync_cb(100.0)

    logger.info(
        "Transcription complete: %d segments, %d words.",
        len(segments_list),
        len(all_words),
    )
    return full_text, segments_list, all_words


async def transcribe_audio(
    audio_path: str,
    progress_callback: Callable[[float], Any] | None = None
) -> tuple[str, list[TranscriptSegment], list[WordTimestamp]]:
    """Asynchronously transcribe audio using faster-whisper.

    Offloads CPU-bound Whisper inference to an executor thread.

    Args:
        audio_path: Absolute path to the WAV audio file.
        progress_callback: Optional callable (async or sync) accepting float (0-100).

    Returns:
        tuple[str, list[TranscriptSegment], list[WordTimestamp]]:
            (full_text, list of TranscriptSegment, list of all WordTimestamp)

    Raises:
        FileNotFoundError: If audio file does not exist.
        RuntimeError: If transcription fails.
    """
    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    loop = asyncio.get_running_loop()

    def sync_cb(pct: float) -> None:
        if progress_callback is None:
            return
        try:
            if inspect.iscoroutinefunction(progress_callback):
                asyncio.run_coroutine_threadsafe(progress_callback(pct), loop)
            else:
                loop.call_soon_threadsafe(progress_callback, pct)
        except Exception as cb_err:
            logger.warning("Transcription progress callback error: %s", cb_err)

    return await loop.run_in_executor(
        None,
        _run_transcription_sync,
        str(path),
        sync_cb if progress_callback else None,
    )
