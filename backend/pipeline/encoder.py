"""Hardware acceleration and video encoder selection utility for FFmpeg."""

import logging
import subprocess
from typing import Any
from backend.config import FFMPEG_PATH, HWACCEL_ENCODER

logger = logging.getLogger(__name__)

_DETECTED_ENCODER: str | None = None


def detect_best_encoder() -> str:
    """Detect available hardware accelerated encoder or fallback to CPU software encoder."""
    global _DETECTED_ENCODER
    if _DETECTED_ENCODER is not None:
        return _DETECTED_ENCODER

    # If user explicitly set an encoder in config (and it's not 'auto')
    if HWACCEL_ENCODER and HWACCEL_ENCODER != "auto":
        _DETECTED_ENCODER = HWACCEL_ENCODER
        logger.info("Using configured video encoder: %s", _DETECTED_ENCODER)
        return _DETECTED_ENCODER

    # Test hardware encoders in order of preference
    # 1. Intel QSV (Quick Sync Video) - tested and supported on this machine
    # 2. NVIDIA NVENC
    # 3. AMD AMF
    # 4. CPU libx264 (Universal fallback)
    candidate_encoders = ["h264_qsv", "h264_nvenc", "h264_amf"]

    for enc in candidate_encoders:
        try:
            # Quick 1-frame probe with null sink to test driver and encoder
            cmd = [
                FFMPEG_PATH,
                "-hide_banner",
                "-loglevel", "error",
                "-f", "lavfi",
                "-i", "color=c=black:s=128x128:d=0.1",
                "-c:v", enc,
                "-f", "null",
                "-"
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=3)
            if res.returncode == 0:
                _DETECTED_ENCODER = enc
                logger.info("Hardware acceleration detected: using GPU encoder '%s'", enc)
                return _DETECTED_ENCODER
        except Exception as exc:
            logger.debug("Encoder %s probe failed: %s", enc, exc)
            continue

    _DETECTED_ENCODER = "libx264"
    logger.info("No hardware encoder available; defaulting to CPU software encoder 'libx264'")
    return _DETECTED_ENCODER


def get_encoder_args(encoder: str | None = None) -> list[str]:
    """Get FFmpeg CLI encoding arguments for the selected encoder.

    Returns optimized parameter list for GPU or CPU.
    """
    enc = encoder or detect_best_encoder()

    if enc == "h264_qsv":
        # Intel Quick Sync Video hardware encoder: high throughput, very low CPU & thermal footprint
        return [
            "-c:v", "h264_qsv",
            "-global_quality", "22",
            "-preset", "veryfast",
        ]
    elif enc == "h264_nvenc":
        # NVIDIA GPU NVENC
        return [
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-cq", "20",
            "-pix_fmt", "yuv420p",
        ]
    elif enc == "h264_amf":
        # AMD GPU AMF
        return [
            "-c:v", "h264_amf",
            "-quality", "speed",
            "-rc", "cqp",
            "-qp_i", "20",
            "-qp_p", "22",
            "-pix_fmt", "nv12",
        ]
    else:
        # Default CPU software encoder
        return [
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
        ]
