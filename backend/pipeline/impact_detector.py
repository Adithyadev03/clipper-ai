"""Screen Shake & Impact Punch Engine for High-Action Highlights.

Detects sudden kinetic peaks (explosions, crashes, gunshots, and camera jumps)
and synthesizes dynamic camera punches and damped sine screen shakes in FFmpeg.
"""

import logging
import math
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import FFMPEG_PATH

logger = logging.getLogger(__name__)


def detect_clip_impacts(
    video_path: str,
    min_distance: float = 1.8,
    max_impacts: int = 5
) -> list[float]:
    """Detect timestamps of high-kinetic impacts (explosions, crashes, flashes) in a clip.

    Analyzes optical luminance bursts (muzzle flashes/fireballs) and frame motion
    accelerations to pinpoint moments worthy of screen shake.

    Args:
        video_path: Path to video file.
        min_distance: Minimum seconds between consecutive impact triggers.
        max_impacts: Maximum number of impact shakes allowed per clip.

    Returns:
        List of relative timestamps (in seconds) where impacts occur.
    """
    v_path = Path(video_path)
    if not v_path.is_file():
        return []

    try:
        cap = cv2.VideoCapture(str(v_path))
        if not cap.isOpened():
            return []

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total_frames <= 15:
            cap.release()
            return []

        # Sample every 2 frames for fast evaluation
        step = 2
        luminances: list[float] = []
        motion_deltas: list[float] = []
        prev_gray: np.ndarray | None = None

        frame_idx = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % step == 0:
                # Downsample to 160x90 for ultra-fast processing
                small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_LINEAR)
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                lum = float(np.mean(gray))
                luminances.append(lum)

                if prev_gray is not None:
                    diff = cv2.absdiff(gray, prev_gray)
                    motion_deltas.append(float(np.mean(diff)))
                else:
                    motion_deltas.append(0.0)

                prev_gray = gray

            frame_idx += 1

        cap.release()

        if len(luminances) < 10:
            return []

        lum_arr = np.array(luminances, dtype=np.float32)
        mot_arr = np.array(motion_deltas, dtype=np.float32)

        # Compute positive luminance impulses (flashes / fireballs)
        lum_deltas = np.diff(lum_arr, prepend=lum_arr[0])
        flash_impulses = np.maximum(0.0, lum_deltas)

        # Combined kinetic impact score per sample
        kinetic_energy = (mot_arr * 0.6) + (flash_impulses * 1.4)

        # Baseline thresholding
        mean_k = float(np.mean(kinetic_energy))
        std_k = float(np.std(kinetic_energy))
        thresh = mean_k + (1.6 * std_k)

        # Find candidate peak timestamps
        sample_interval = float(step) / float(fps)
        impact_candidates: list[tuple[float, float]] = []  # (timestamp, energy)

        for i in range(1, len(kinetic_energy) - 1):
            val = kinetic_energy[i]
            if val > thresh and val > kinetic_energy[i - 1] and val >= kinetic_energy[i + 1]:
                t = i * sample_interval
                # Exclude first 0.4s and last 0.5s of clip to keep edges clean
                if t >= 0.4 and t <= (total_frames / fps) - 0.5:
                    impact_candidates.append((t, val))

        # Sort candidate impacts by energy descending
        impact_candidates.sort(key=lambda x: x[1], reverse=True)

        # Suppress impacts closer than min_distance
        chosen_times: list[float] = []
        for t, val in impact_candidates:
            if all(abs(t - ct) >= min_distance for ct in chosen_times):
                chosen_times.append(round(t, 2))
                if len(chosen_times) >= max_impacts:
                    break

        chosen_times.sort()
        logger.info("Detected %d impact moments in %s: %s", len(chosen_times), v_path.name, chosen_times)
        return chosen_times

    except Exception as e:
        logger.warning("Error detecting impacts in %s: %s", video_path, e)
        return []


def build_screen_shake_filter(
    impact_timestamps: list[float],
    intensity: float = 1.0,
    width: int = 1080,
    height: int = 1920
) -> str | None:
    """Build an FFmpeg crop + scale filter expression for dynamic screen shake.

    Applies:
      1. Momentary zoom punch (4-6% scale-in).
      2. Damped oscillating sine shake in X (52Hz) and Y (66Hz) over 0.35 seconds.
      3. Scale back to target dimensions, eliminating edge artifacts.

    Args:
        impact_timestamps: List of timestamps (seconds) where impacts trigger.
        intensity: Shake multiplier (1.0 = standard, 1.4 = heavy).
        width: Output target width.
        height: Output target height.

    Returns:
        FFmpeg filter string (e.g. "crop=...:scale=1080:1920") or None if no impacts.
    """
    if not impact_timestamps:
        return None

    # Base shake amplitude in pixels
    amp_x = 22.0 * intensity
    amp_y = 16.0 * intensity
    duration = 0.35  # Shake duration per impact

    terms_x = []
    terms_y = []

    for t in impact_timestamps:
        t_start = round(t, 2)
        t_end = round(t + duration, 2)
        # Damped sine wave: A * sin(freq * (t - t0)) * exp(-decay * (t - t0))
        decay_expr = f"exp(-9.0*(t-{t_start:.2f}))"
        osc_x = f"sin(52.0*(t-{t_start:.2f}))"
        osc_y = f"cos(66.0*(t-{t_start:.2f}))"
        gate = f"between(t,{t_start:.2f},{t_end:.2f})"

        terms_x.append(f"{amp_x:.1f}*{osc_x}*{decay_expr}*{gate}")
        terms_y.append(f"{amp_y:.1f}*{osc_y}*{decay_expr}*{gate}")

    expr_x = "(iw-ow)/2 + " + " + ".join(terms_x)
    expr_y = "(ih-oh)/2 + " + " + ".join(terms_y)

    # Crop to 94% of dimensions to give a 3% border padding for the shake offset,
    # then scale back smoothly to full target 1080x1920 resolution.
    shake_filter = (
        f"crop=w=iw*0.94:h=ih*0.94:x='{expr_x}':y='{expr_y}',"
        f"scale={width}:{height}"
    )

    return shake_filter
