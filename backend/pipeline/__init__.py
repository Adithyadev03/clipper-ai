"""ClipperAI processing pipeline package."""

from backend.pipeline.audio_extractor import extract_audio, get_video_info
from backend.pipeline.clip_cutter import cut_clip
from backend.pipeline.manager import PipelineManager, pipeline_manager
from backend.pipeline.moment_detector import detect_moments
from backend.pipeline.reframer import reframe_clip
from backend.pipeline.subtitle_burner import burn_subtitles, generate_ass_subtitles
from backend.pipeline.transcriber import transcribe_audio

__all__ = [
    "extract_audio",
    "get_video_info",
    "transcribe_audio",
    "detect_moments",
    "cut_clip",
    "reframe_clip",
    "generate_ass_subtitles",
    "burn_subtitles",
    "PipelineManager",
    "pipeline_manager",
]
