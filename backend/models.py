"""Pydantic models for API request/response schemas."""

from pydantic import BaseModel, Field


# ── Video ─────────────────────────────────────────────────────────────────

class VideoMeta(BaseModel):
    id: str
    filename: str
    original_filename: str
    file_size: int = 0
    duration: float = 0
    width: int = 0
    height: int = 0
    fps: float = 0
    codec: str = ""
    status: str = "uploaded"
    error_message: str = ""
    clip_mode: str = "best_overall"
    target_duration: int = 40
    created_at: str = ""
    updated_at: str = ""


class ProcessRequest(BaseModel):
    mode: str = Field(
        default="best_overall",
        description="Clipping mode: funny, interesting, educational, motivational, controversial, gameplay, best_overall"
    )
    target_duration: int = Field(
        default=40,
        ge=15, le=120,
        description="Target clip duration in seconds (15, 30, 45, 60, etc.)"
    )
    framing_mode: str = Field(
        default="crop",
        description="Vertical framing mode: 'crop' (9:16 smart dynamic motion crop), 'blur_pad' (9:16 blurred background canvas), or 'streamer_pip' (gameplay + corner streamer facecam PiP)"
    )
    censor_profanity: bool = Field(
        default=False,
        description="Whether to censor profanity in subtitles"
    )
    screen_shake: bool = Field(
        default=True,
        description="Whether to apply dynamic camera shake and impact punches on explosions/gunshots"
    )
    animated_emojis: bool = Field(
        default=True,
        description="Whether to automatically associate animated emojis with viral spoken keywords"
    )


# ── Clip ──────────────────────────────────────────────────────────────────

class ClipMeta(BaseModel):
    id: str
    video_id: str
    title: str = ""
    description: str = ""
    transcript_text: str = ""
    category: str = ""
    start_time: float = 0
    end_time: float = 0
    duration: float = 0
    score: float = 0
    reasoning: str = ""
    status: str = "pending"
    subtitle_preset: str = "classic_white"
    crop_x: int = 0
    crop_y: int = 0
    crop_w: int = 0
    crop_h: int = 0
    progress_bar_style: str = "smooth"
    progress_bar_color: str = "#6366F1"
    progress_bar_height: int = 10
    hook_text: str = ""
    hook_type: str = "Engaging Hook"
    hook_score: float = 7.5
    sarcasm_score: float = 0.0
    seriousness_score: float = 5.0
    curiosity_score: float = 5.0
    tension_score: float = 5.0
    hook_breakdown: str = ""
    framing_mode: str = "crop"
    censor_profanity: bool = False
    screen_shake: bool = True
    animated_emojis: bool = True
    action_score: float = 0.0
    entertainment_score: float = 0.0
    dialogue_score: float = 0.0
    visual_score: float = 0.0
    screen_shake: bool = True
    animated_emojis: bool = True
    sound_events: list[str] = []
    title_options: list[dict] = []
    hashtags: list[str] = []
    output_path: str = ""
    thumbnail_path: str = ""
    created_at: str = ""
    updated_at: str = ""


class ClipUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    transcript_text: str | None = None
    start_time: float | None = None
    end_time: float | None = None
    subtitle_preset: str | None = None
    crop_x: int | None = None
    crop_y: int | None = None
    crop_w: int | None = None
    crop_h: int | None = None
    progress_bar_style: str | None = None
    progress_bar_color: str | None = None
    progress_bar_height: int | None = None
    hook_text: str | None = None
    hook_type: str | None = None
    hook_score: float | None = None
    sarcasm_score: float | None = None
    seriousness_score: float | None = None
    curiosity_score: float | None = None
    tension_score: float | None = None
    hook_breakdown: str | None = None
    framing_mode: str | None = None
    censor_profanity: bool | None = None
    screen_shake: bool | None = None
    animated_emojis: bool | None = None
    action_score: float | None = None
    entertainment_score: float | None = None
    dialogue_score: float | None = None
    visual_score: float | None = None
    sound_events: list[str] | None = None
    title_options: list[dict] | None = None
    hashtags: list[str] | None = None


class ExportRequest(BaseModel):
    clip_ids: list[str]


# ── Transcript ────────────────────────────────────────────────────────────

class WordTimestamp(BaseModel):
    word: str
    start: float
    end: float
    confidence: float = 1.0


class TranscriptSegment(BaseModel):
    id: int = 0
    start: float
    end: float
    text: str
    words: list[WordTimestamp] = []


class TranscriptMeta(BaseModel):
    id: str
    video_id: str
    full_text: str = ""
    segments: list[TranscriptSegment] = []
    word_timestamps: list[WordTimestamp] = []
    language: str = "en"
    created_at: str = ""


# ── Moment Detection ─────────────────────────────────────────────────────

class DetectedMoment(BaseModel):
    start: float
    end: float
    title: str
    description: str
    category: str
    score: float = Field(ge=0, le=10)
    reasoning: str
    transcript_text: str = ""
    hook_text: str = ""
    hook_type: str = "Engaging Hook"
    hook_score: float = 7.5
    sarcasm_score: float = 0.0
    seriousness_score: float = 5.0
    curiosity_score: float = 5.0
    tension_score: float = 5.0
    hook_breakdown: str = ""
    action_score: float = 0.0
    entertainment_score: float = 0.0
    dialogue_score: float = 0.0
    visual_score: float = 0.0
    screen_shake: bool = True
    animated_emojis: bool = True
    sound_events: list[str] = []


# ── WebSocket ─────────────────────────────────────────────────────────────

class ProgressUpdate(BaseModel):
    video_id: str
    stage: str
    stage_number: int = 0
    total_stages: int = 6
    progress: float = 0  # 0-100
    message: str = ""
    clip_count: int = 0
    current_clip: int = 0
    error: str = ""


# ── Settings ──────────────────────────────────────────────────────────────

class AppSettings(BaseModel):
    openai_api_key: str = ""
    whisper_model: str = "base"
    default_subtitle_preset: str = "classic_white"
    default_clip_duration: int = 40
