"""SQLite database setup and helpers using aiosqlite."""

import aiosqlite
import json
from datetime import datetime, timezone
from pathlib import Path
from backend.config import DB_PATH

_db: aiosqlite.Connection | None = None


async def get_db() -> aiosqlite.Connection:
    """Return the singleton database connection."""
    global _db
    if _db is None:
        _db = await aiosqlite.connect(str(DB_PATH))
        _db.row_factory = aiosqlite.Row
        await _db.execute("PRAGMA journal_mode=WAL")
        await _db.execute("PRAGMA foreign_keys=ON")
    return _db


async def close_db():
    """Close the database connection."""
    global _db
    if _db:
        await _db.close()
        _db = None


async def init_db():
    """Create tables if they don't exist."""
    db = await get_db()
    await db.executescript("""
        CREATE TABLE IF NOT EXISTS videos (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            path TEXT NOT NULL,
            file_size INTEGER DEFAULT 0,
            duration REAL DEFAULT 0,
            width INTEGER DEFAULT 0,
            height INTEGER DEFAULT 0,
            fps REAL DEFAULT 0,
            codec TEXT DEFAULT '',
            status TEXT DEFAULT 'uploaded',
            error_message TEXT DEFAULT '',
            clip_mode TEXT DEFAULT 'best_overall',
            target_duration INTEGER DEFAULT 40,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS transcripts (
            id TEXT PRIMARY KEY,
            video_id TEXT NOT NULL,
            full_text TEXT DEFAULT '',
            segments TEXT DEFAULT '[]',
            word_timestamps TEXT DEFAULT '[]',
            language TEXT DEFAULT 'en',
            created_at TEXT NOT NULL,
            FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS clips (
            id TEXT PRIMARY KEY,
            video_id TEXT NOT NULL,
            title TEXT DEFAULT '',
            description TEXT DEFAULT '',
            transcript_text TEXT DEFAULT '',
            category TEXT DEFAULT '',
            start_time REAL NOT NULL,
            end_time REAL NOT NULL,
            duration REAL DEFAULT 0,
            score REAL DEFAULT 0,
            reasoning TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            subtitle_preset TEXT DEFAULT 'classic_white',
            crop_x INTEGER DEFAULT 0,
            crop_y INTEGER DEFAULT 0,
            crop_w INTEGER DEFAULT 0,
            crop_h INTEGER DEFAULT 0,
            progress_bar_style TEXT DEFAULT 'smooth',
            progress_bar_color TEXT DEFAULT '#6366F1',
            progress_bar_height INTEGER DEFAULT 10,
            hook_text TEXT DEFAULT '',
            hook_type TEXT DEFAULT '',
            hook_score REAL DEFAULT 0,
            sarcasm_score REAL DEFAULT 0,
            seriousness_score REAL DEFAULT 0,
            curiosity_score REAL DEFAULT 0,
            tension_score REAL DEFAULT 0,
            hook_breakdown TEXT DEFAULT '',
            framing_mode TEXT DEFAULT 'crop',
            censor_profanity INTEGER DEFAULT 0,
            screen_shake INTEGER DEFAULT 1,
            animated_emojis INTEGER DEFAULT 1,
            action_score REAL DEFAULT 0,
            entertainment_score REAL DEFAULT 0,
            dialogue_score REAL DEFAULT 0,
            visual_score REAL DEFAULT 0,
            sound_events TEXT DEFAULT '[]',
            title_options TEXT DEFAULT '[]',
            hashtags TEXT DEFAULT '[]',
            output_path TEXT DEFAULT '',
            thumbnail_path TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
        );
    """)

    # Safe migration: ensure progress bar and hook analysis columns exist in existing database
    for col_sql in [
        "ALTER TABLE clips ADD COLUMN progress_bar_style TEXT DEFAULT 'smooth'",
        "ALTER TABLE clips ADD COLUMN progress_bar_color TEXT DEFAULT '#6366F1'",
        "ALTER TABLE clips ADD COLUMN progress_bar_height INTEGER DEFAULT 10",
        "ALTER TABLE clips ADD COLUMN hook_text TEXT DEFAULT ''",
        "ALTER TABLE clips ADD COLUMN hook_type TEXT DEFAULT ''",
        "ALTER TABLE clips ADD COLUMN hook_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN sarcasm_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN seriousness_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN curiosity_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN tension_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN hook_breakdown TEXT DEFAULT ''",
        "ALTER TABLE clips ADD COLUMN framing_mode TEXT DEFAULT 'crop'",
        "ALTER TABLE clips ADD COLUMN censor_profanity INTEGER DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN screen_shake INTEGER DEFAULT 1",
        "ALTER TABLE clips ADD COLUMN animated_emojis INTEGER DEFAULT 1",
        "ALTER TABLE clips ADD COLUMN action_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN entertainment_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN dialogue_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN visual_score REAL DEFAULT 0",
        "ALTER TABLE clips ADD COLUMN sound_events TEXT DEFAULT '[]'",
        "ALTER TABLE clips ADD COLUMN title_options TEXT DEFAULT '[]'",
        "ALTER TABLE clips ADD COLUMN hashtags TEXT DEFAULT '[]'",
    ]:
        try:
            await db.execute(col_sql)
        except Exception:
            pass

    # Backfill hook analysis for any existing clips with empty hook_breakdown
    try:
        from backend.pipeline.hook_analyzer import analyze_hook
        cursor = await db.execute(
            "SELECT id, transcript_text, title, duration FROM clips WHERE hook_breakdown IS NULL OR hook_breakdown = ''"
        )
        rows = await cursor.fetchall()
        for r in rows:
            c_id = r["id"]
            c_text = r["transcript_text"] or r["title"] or ""
            c_dur = float(r["duration"] or 30.0)
            if c_text:
                h_res = analyze_hook(c_text, duration=c_dur)
                await db.execute(
                    """UPDATE clips SET
                       hook_text = ?, hook_type = ?, hook_score = ?,
                       sarcasm_score = ?, seriousness_score = ?,
                       curiosity_score = ?, tension_score = ?,
                       hook_breakdown = ?
                       WHERE id = ?""",
                    (
                        h_res["hook_text"],
                        h_res["hook_type"],
                        h_res["hook_score"],
                        h_res["sarcasm_score"],
                        h_res["seriousness_score"],
                        h_res["curiosity_score"],
                        h_res["tension_score"],
                        h_res["hook_breakdown"],
                        c_id
                    )
                )
    except Exception as e:
        logger.warning("Could not auto-backfill hook analysis: %s", e)

    # Backfill title options and hashtags for existing clips
    try:
        from backend.pipeline.metadata_generator import generate_clip_metadata
        cursor = await db.execute(
            "SELECT * FROM clips WHERE title_options IS NULL OR title_options = '[]' OR title_options = ''"
        )
        rows = await cursor.fetchall()
        for r in rows:
            c_dict = _format_clip_row(r)
            if c_dict:
                meta = generate_clip_metadata(c_dict)
                await db.execute(
                    """UPDATE clips SET title_options = ?, hashtags = ? WHERE id = ?""",
                    (json.dumps(meta["title_options"]), json.dumps(meta["hashtags"]), c_dict["id"])
                )
    except Exception as e:
        logger.warning("Could not auto-backfill title options and hashtags: %s", e)

    await db.commit()


def now_iso() -> str:
    """Return current UTC time as ISO string."""
    return datetime.now(timezone.utc).isoformat()


# ── Video CRUD ────────────────────────────────────────────────────────────

async def create_video(video_id: str, filename: str, original_filename: str,
                       path: str, file_size: int) -> dict:
    db = await get_db()
    ts = now_iso()
    await db.execute(
        """INSERT INTO videos (id, filename, original_filename, path, file_size,
           created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (video_id, filename, original_filename, path, file_size, ts, ts)
    )
    await db.commit()
    return await get_video(video_id)


async def get_video(video_id: str) -> dict | None:
    db = await get_db()
    cursor = await db.execute("SELECT * FROM videos WHERE id = ?", (video_id,))
    row = await cursor.fetchone()
    return dict(row) if row else None


async def get_all_videos() -> list[dict]:
    db = await get_db()
    cursor = await db.execute("SELECT * FROM videos ORDER BY created_at DESC")
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


async def update_video(video_id: str, **kwargs) -> dict | None:
    db = await get_db()
    kwargs["updated_at"] = now_iso()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [video_id]
    await db.execute(f"UPDATE videos SET {sets} WHERE id = ?", vals)
    await db.commit()
    return await get_video(video_id)


async def delete_video(video_id: str):
    db = await get_db()
    await db.execute("DELETE FROM videos WHERE id = ?", (video_id,))
    await db.commit()


# ── Transcript CRUD ──────────────────────────────────────────────────────

async def create_transcript(transcript_id: str, video_id: str,
                            full_text: str, segments: list, word_timestamps: list,
                            language: str = "en") -> dict:
    db = await get_db()
    ts = now_iso()
    await db.execute(
        """INSERT INTO transcripts (id, video_id, full_text, segments,
           word_timestamps, language, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (transcript_id, video_id, full_text, json.dumps(segments),
         json.dumps(word_timestamps), language, ts)
    )
    await db.commit()
    return await get_transcript_by_video(video_id)


async def get_transcript_by_video(video_id: str) -> dict | None:
    db = await get_db()
    cursor = await db.execute(
        "SELECT * FROM transcripts WHERE video_id = ?", (video_id,))
    row = await cursor.fetchone()
    if not row:
        return None
    d = dict(row)
    d["segments"] = json.loads(d["segments"])
    d["word_timestamps"] = json.loads(d["word_timestamps"])
    return d


# ── Clip CRUD ────────────────────────────────────────────────────────────

async def create_clip(clip_id: str, video_id: str, title: str,
                      description: str, transcript_text: str, category: str,
                      start_time: float, end_time: float, score: float,
                      reasoning: str, progress_bar_style: str = "smooth",
                      progress_bar_color: str = "#6366F1",
                      progress_bar_height: int = 10,
                      hook_text: str = "",
                      hook_type: str = "Engaging Hook",
                      hook_score: float = 7.5,
                      sarcasm_score: float = 0.0,
                      seriousness_score: float = 5.0,
                      curiosity_score: float = 5.0,
                      tension_score: float = 5.0,
                      hook_breakdown: str = "",
                      framing_mode: str = "crop",
                      censor_profanity: bool = False,
                      screen_shake: bool = True,
                      animated_emojis: bool = True,
                      action_score: float = 0.0,
                      entertainment_score: float = 0.0,
                      dialogue_score: float = 0.0,
                      visual_score: float = 0.0,
                      sound_events: list | None = None,
                      title_options: list | None = None,
                      hashtags: list | None = None) -> dict:
    db = await get_db()
    ts = now_iso()
    duration = end_time - start_time
    sound_events_json = json.dumps(sound_events or [])
    title_options_json = json.dumps(title_options or [])
    hashtags_json = json.dumps(hashtags or [])
    await db.execute(
        """INSERT INTO clips (id, video_id, title, description, transcript_text,
           category, start_time, end_time, duration, score, reasoning,
           progress_bar_style, progress_bar_color, progress_bar_height,
           hook_text, hook_type, hook_score, sarcasm_score, seriousness_score,
           curiosity_score, tension_score, hook_breakdown,
           framing_mode, censor_profanity, screen_shake, animated_emojis, action_score, entertainment_score,
           dialogue_score, visual_score, sound_events, title_options, hashtags,
           created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (clip_id, video_id, title, description, transcript_text, category,
         start_time, end_time, duration, score, reasoning,
         progress_bar_style, progress_bar_color, progress_bar_height,
         hook_text, hook_type, hook_score, sarcasm_score, seriousness_score,
         curiosity_score, tension_score, hook_breakdown,
         framing_mode, 1 if censor_profanity else 0, 1 if screen_shake else 0, 1 if animated_emojis else 0,
         action_score, entertainment_score,
         dialogue_score, visual_score, sound_events_json, title_options_json, hashtags_json,
         ts, ts)
    )
    await db.commit()
    return await get_clip(clip_id)


def _format_clip_row(row: Any) -> dict | None:
    if not row:
        return None
    d = dict(row)
    if "censor_profanity" in d:
        d["censor_profanity"] = bool(d["censor_profanity"])
    if "screen_shake" in d:
        d["screen_shake"] = bool(d["screen_shake"])
    if "animated_emojis" in d:
        d["animated_emojis"] = bool(d["animated_emojis"])
    if "sound_events" in d and isinstance(d["sound_events"], str):
        try:
            d["sound_events"] = json.loads(d["sound_events"])
        except Exception:
            d["sound_events"] = []
    if "title_options" in d and isinstance(d["title_options"], str):
        try:
            d["title_options"] = json.loads(d["title_options"])
        except Exception:
            d["title_options"] = []
    elif "title_options" not in d or d["title_options"] is None:
        d["title_options"] = []

    if "hashtags" in d and isinstance(d["hashtags"], str):
        try:
            d["hashtags"] = json.loads(d["hashtags"])
        except Exception:
            d["hashtags"] = []
    elif "hashtags" not in d or d["hashtags"] is None:
        d["hashtags"] = []

    return d


async def get_clip(clip_id: str) -> dict | None:
    db = await get_db()
    cursor = await db.execute("SELECT * FROM clips WHERE id = ?", (clip_id,))
    row = await cursor.fetchone()
    return _format_clip_row(row)


async def get_clips_by_video(video_id: str) -> list[dict]:
    db = await get_db()
    cursor = await db.execute(
        "SELECT * FROM clips WHERE video_id = ? ORDER BY score DESC",
        (video_id,))
    rows = await cursor.fetchall()
    return [_format_clip_row(r) for r in rows if r]


async def update_clip(clip_id: str, **kwargs) -> dict | None:
    db = await get_db()
    kwargs["updated_at"] = now_iso()
    # Serialize JSON fields if passed as Python objects
    if "title_options" in kwargs and isinstance(kwargs["title_options"], (list, dict)):
        kwargs["title_options"] = json.dumps(kwargs["title_options"])
    if "hashtags" in kwargs and isinstance(kwargs["hashtags"], list):
        kwargs["hashtags"] = json.dumps(kwargs["hashtags"])
    if "sound_events" in kwargs and isinstance(kwargs["sound_events"], list):
        kwargs["sound_events"] = json.dumps(kwargs["sound_events"])

    if "screen_shake" in kwargs and isinstance(kwargs["screen_shake"], bool):
        kwargs["screen_shake"] = 1 if kwargs["screen_shake"] else 0
    if "animated_emojis" in kwargs and isinstance(kwargs["animated_emojis"], bool):
        kwargs["animated_emojis"] = 1 if kwargs["animated_emojis"] else 0
    if "censor_profanity" in kwargs and isinstance(kwargs["censor_profanity"], bool):
        kwargs["censor_profanity"] = 1 if kwargs["censor_profanity"] else 0

    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [clip_id]
    await db.execute(f"UPDATE clips SET {sets} WHERE id = ?", vals)
    await db.commit()
    return await get_clip(clip_id)


async def delete_clips_by_video(video_id: str):
    db = await get_db()
    await db.execute("DELETE FROM clips WHERE video_id = ?", (video_id,))
    await db.commit()
