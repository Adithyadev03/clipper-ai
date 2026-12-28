# ClipperAI

Local-first AI video clipping studio that turns long-form podcasts, gameplay recordings, and livestreams into ready-to-post **9:16 vertical shorts** (1080x1920) — complete with neural face tracking, automatic streamer PiP detection, stylized captions, impact effects, and social metadata kits.

Runs **100% locally** out of the box (no paid API required), with optional OpenAI integration for LLM-assisted moment detection.

## Key Features

- **End-to-End 6-Stage Pipeline** — Audio extraction, `faster-whisper` transcription with word-level timestamps, moment detection, FFmpeg cutting, smart vertical reframing, and subtitle/thumbnail rendering with live WebSocket progress updates.
- **YuNet Neural Face Tracking & Reframing** — Uses OpenCV + YuNet (`face_detection_yunet_2023mar.onnx`) with anatomical landmark verification, upper-body filtering, smart portrait punch-in, and hysteresis-based speaker cluster snapping to keep active speakers framed cleanly.
- **Auto Stream Layout Detection & Streamer PiP** — Samples frames across the source video to classify content as `streaming`, `gameplay`, or `podcast`. For streaming clips, extracts the corner facecam and composites it as a rounded top-right PiP bubble over the 9:16 gameplay feed while preserving the original audio.
- **Multiple Framing Modes** — Supports `Smart Crop`, `Streamer PiP`, `Blurred Canvas` (`blur_pad`), and manual horizontal crop adjustments inside the editor.
- **Gameplay Action Engine** — Combines audio/visual activity scoring to surface high-intensity gameplay moments without relying solely on speech transcripts.
- **Stylized Subtitles & Audio Polish** — Generates ASS captions (including presets, optional profanity censoring, and keyword-triggered animated emojis), dynamic impact screen shake, and EBU R128 loudness normalization for YouTube Shorts / Reels / TikTok.
- **Social Copy Kit** — Generates copy-ready titles, descriptions, and platform-optimized hashtag packages (YouTube Shorts, TikTok, Reels) per clip.
- **In-Browser Clip Studio** — Vanilla JS single-page app for uploading videos, monitoring live pipeline progress, previewing clips, adjusting trim/framing/subtitles, regenerating individual clips, and exporting.

## Architecture

```text
clipper/
├── run.py                          # Uvicorn entrypoint (Windows Proactor loop aware)
├── backend/
│   ├── main.py                     # FastAPI app, CORS, routers & static mounts
│   ├── config.py                   # Environment-driven configuration
│   ├── database.py                 # Async SQLite persistence (aiosqlite)
│   ├── models.py                   # Pydantic schemas
│   ├── routes/
│   │   ├── upload.py               # Video upload endpoints
│   │   ├── processing.py           # Pipeline trigger endpoints
│   │   ├── clips.py                # Clip CRUD, regeneration, streaming & social-kit APIs
│   │   └── websocket.py            # Real-time processing progress stream
│   ├── pipeline/
│   │   ├── manager.py              # 6-stage pipeline orchestrator
│   │   ├── audio_extractor.py      # FFmpeg audio extraction & video probing
│   │   ├── transcriber.py          # Local faster-whisper transcription
│   │   ├── moment_detector.py      # OpenAI (optional) / heuristic moment detection
│   │   ├── visual_detector.py      # Audio/visual gameplay moment detection
│   │   ├── hook_analyzer.py        # Hook scoring & categorization
│   │   ├── stream_detector.py      # YuNet corner-facecam layout classifier
│   │   ├── reframer.py             # Neural speaker tracking, blur pad & Streamer PiP compositor
│   │   ├── clip_cutter.py          # Segment cutting
│   │   ├── impact_detector.py      # Impact / spike detection for screen shake
│   │   ├── emoji_engine.py         # Keyword-to-emoji subtitle mapping
│   │   ├── subtitle_burner.py      # ASS generation, burn-in & EBU R128 loudnorm
│   │   ├── metadata_generator.py   # Titles, descriptions & hashtag kits
│   │   └── encoder.py              # Hardware encoder auto-detection (QSV/NVENC/AMF/x264)
│   └── storage/
│       └── face_detection_yunet_2023mar.onnx
└── frontend/
    ├── index.html
    ├── css/
    └── js/                         # Vanilla ES module SPA (upload, processing, clips, editor, settings)
```

## Tech Stack

- **Backend:** Python, FastAPI, Uvicorn, Pydantic v2, aiosqlite, WebSockets
- **AI / Computer Vision:** `faster-whisper`, OpenCV (`opencv-python-headless`), YuNet ONNX, NumPy, OpenAI SDK (optional)
- **Media Processing:** FFmpeg / FFprobe (with auto-detected hardware encoding: Intel QSV, NVIDIA NVENC, AMD AMF, or `libx264`)
- **Frontend:** Vanilla HTML/CSS/JavaScript (ES modules, no build step required)

## Getting Started

### Prerequisites

- Python 3.10+
- **FFmpeg** and **FFprobe** installed and available on `PATH`

### Installation

```bash
pip install -r backend/requirements.txt
cp .env.example .env   # Optional: customize Whisper model, encoder, or add OPENAI_API_KEY
```

### Run

```bash
python run.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

> **Note:** Leaving `OPENAI_API_KEY` blank in `.env` uses the built-in local heuristic moment detector. (The API key field on the frontend Settings page currently stores the key only in browser state; configure `OPENAI_API_KEY` via `.env` for backend LLM detection.)

## License

Copyright (c) 2026 Adithyadev M. **All rights reserved.** See [LICENSE](LICENSE) for full terms.
