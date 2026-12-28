"""Video reframing module converting horizontal video to 9:16 vertical using neural YuNet face tracking and portrait punch-in."""

import asyncio
import inspect
import logging
import re
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from backend.config import FFMPEG_PATH, OUTPUT_HEIGHT, OUTPUT_WIDTH, STORAGE_DIR
from backend.pipeline.encoder import detect_best_encoder, get_encoder_args
from backend.pipeline.stream_detector import detect_stream_layout

logger = logging.getLogger(__name__)

YUNET_MODEL_PATH = STORAGE_DIR / "face_detection_yunet_2023mar.onnx"


# ── Neural Face & Landmark Detection (YuNet) ─────────────────────────────────

def _get_yunet_detector(width: int, height: int) -> Any | None:
    """Create or configure a cv2.FaceDetectorYN deep CNN model instance."""
    if not hasattr(cv2, "FaceDetectorYN"):
        return None
    if not YUNET_MODEL_PATH.is_file() or YUNET_MODEL_PATH.stat().st_size < 10000:
        return None

    try:
        detector = cv2.FaceDetectorYN.create(
            model=str(YUNET_MODEL_PATH),
            config="",
            input_size=(width, height),
            score_threshold=0.60,
            nms_threshold=0.30,
            top_k=5000
        )
        return detector
    except Exception as e:
        logger.warning("Could not initialize cv2.FaceDetectorYN: %s", e)
        return None


def _detect_faces_yunet(
    small_bgr: np.ndarray,
    detector: Any,
    orig_w: int,
    orig_h: int
) -> list[dict[str, Any]]:
    """Detect faces and exact landmarks using YuNet deep neural network.

    Rejects false positives (knees, folded trousers, tables, coffee cups)
    by strictly verifying eye-mouth geometry and neural detection confidence.
    """
    sh, sw = small_bgr.shape[:2]
    detector.setInputSize((sw, sh))
    _, raw_faces = detector.detect(small_bgr)

    if raw_faces is None or len(raw_faces) == 0:
        return []

    sx = orig_w / float(sw)
    sy = orig_h / float(sh)

    valid_faces: list[dict[str, Any]] = []

    for f in raw_faces:
        conf = float(f[14])
        if conf < 0.60:
            continue

        fx = float(f[0] * sx)
        fy = float(f[1] * sy)
        fw = float(f[2] * sx)
        fh = float(f[3] * sy)

        # Facial landmarks (scaled to original video resolution)
        r_eye = (float(f[4] * sx), float(f[5] * sy))
        l_eye = (float(f[6] * sx), float(f[7] * sy))
        nose = (float(f[8] * sx), float(f[9] * sy))
        r_mouth = (float(f[10] * sx), float(f[11] * sy))
        l_mouth = (float(f[12] * sx), float(f[13] * sy))

        eyes_y = (r_eye[1] + l_eye[1]) / 2.0
        mouth_y = (r_mouth[1] + l_mouth[1]) / 2.0

        # Strict Anatomical Verification:
        # 1. Height positioning: Human faces are strictly in the upper 55% of video
        # Rejects knee wrinkles, lap patterns, folded trousers, shoe reflections, and floor shadows
        if fy > (orig_h * 0.55) or eyes_y > (orig_h * 0.55):
            continue

        # 2. Eyes must be above the mouth (rejects inverted patterns, knees, and objects)
        if eyes_y >= (mouth_y - 8.0):
            continue

        # 3. Aspect ratio check (human faces are roughly 0.65 to 1.45)
        aspect = fw / max(1.0, fh)
        if not (0.65 <= aspect <= 1.45):
            continue

        # 4. Minimum width
        if fw < 40:
            continue

        cx = fx + (fw / 2.0)
        cy = fy + (fh / 2.0)

        # Mouth landmark bounding sub-region for high-precision speech activity detection
        mouth_w = abs(l_mouth[0] - r_mouth[0]) or (fw * 0.4)
        m_x1 = max(0.0, min(r_mouth[0], l_mouth[0]) - (0.25 * mouth_w))
        m_x2 = min(float(orig_w), max(r_mouth[0], l_mouth[0]) + (0.25 * mouth_w))
        m_y1 = max(0.0, min(r_mouth[1], l_mouth[1]) - (0.35 * mouth_w))
        m_y2 = min(float(orig_h), max(r_mouth[1], l_mouth[1]) + (0.55 * mouth_w))

        valid_faces.append({
            "cx": cx,
            "cy": cy,
            "w": fw,
            "h": fh,
            "eyes_y": eyes_y,
            "mouth_y": mouth_y,
            "mouth_box": (m_x1, m_y1, m_x2, m_y2),
            "conf": conf,
            "area": fw * fh,
        })

    return valid_faces


# ── Fallback Haar Cascade Detection ──────────────────────────────────────────

def _detect_faces_haar_fallback(
    gray_small: np.ndarray,
    scale: float,
    frame_h: int,
    cascades: list[Any]
) -> list[dict[str, Any]]:
    """Fallback Haar cascade face detection if YuNet is unavailable."""
    raw_detections: list[Any] = []
    for c in cascades:
        try:
            det = c.detectMultiScale(gray_small, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
            if len(det) > 0:
                raw_detections.extend(det)
        except Exception:
            continue

    valid_faces: list[dict[str, Any]] = []
    for (fx, fy, fw, fh) in raw_detections:
        orig_x = float(fx / scale)
        orig_y = float(fy / scale)
        orig_w = float(fw / scale)
        orig_h = float(fh / scale)

        if orig_y > (frame_h * 0.55):
            continue
        aspect = orig_w / max(1.0, orig_h)
        if not (0.70 <= aspect <= 1.35) or orig_w < 50:
            continue

        cx = orig_x + (orig_w / 2.0)
        cy = orig_y + (orig_h / 2.0)
        eyes_y = orig_y + (orig_h * 0.35)
        m_y1 = orig_y + (orig_h * 0.65)
        m_y2 = orig_y + (orig_h * 0.95)
        m_x1 = orig_x + (orig_w * 0.20)
        m_x2 = orig_x + (orig_w * 0.80)

        valid_faces.append({
            "cx": cx,
            "cy": cy,
            "w": orig_w,
            "h": orig_h,
            "eyes_y": eyes_y,
            "mouth_y": orig_y + (orig_h * 0.80),
            "mouth_box": (m_x1, m_y1, m_x2, m_y2),
            "conf": 0.75,
            "area": orig_w * orig_h,
        })

    return valid_faces


def _detect_mouth_activity(
    curr_gray: np.ndarray,
    prev_gray: np.ndarray | None,
    mouth_box: tuple[float, float, float, float],
    scale: float
) -> float:
    """Calculate pixel motion delta strictly within the anatomical mouth region."""
    if prev_gray is None:
        return 0.0

    m_x1, m_y1, m_x2, m_y2 = mouth_box
    sx1 = int(m_x1 * scale)
    sy1 = int(m_y1 * scale)
    sx2 = int(m_x2 * scale)
    sy2 = int(m_y2 * scale)

    h_img, w_img = curr_gray.shape[:2]
    sx1 = max(0, min(w_img - 2, sx1))
    sx2 = max(sx1 + 2, min(w_img, sx2))
    sy1 = max(0, min(h_img - 2, sy1))
    sy2 = max(sy1 + 2, min(h_img, sy2))

    m_curr = curr_gray[sy1:sy2, sx1:sx2]
    m_prev = prev_gray[sy1:sy2, sx1:sx2]

    if m_curr.shape != m_prev.shape:
        return 0.0

    diff = cv2.absdiff(m_curr, m_prev)
    return float(np.mean(diff))


def _cluster_face_positions(face_xs: list[float], min_sep: float = 180.0) -> list[float]:
    """Find distinct speaker position clusters (e.g. Left Speaker at X~590, Right Speaker at X~1350)."""
    if not face_xs:
        return []
    sorted_xs = sorted(face_xs)
    clusters = [[sorted_xs[0]]]
    for x in sorted_xs[1:]:
        if abs(x - clusters[-1][-1]) < min_sep:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    valid_clusters = [float(np.median(c)) for c in clusters if len(c) >= max(2, int(len(face_xs) * 0.04))]
    return sorted(valid_clusters)


def _snap_to_nearest_cluster(target_x: float, clusters: list[float]) -> float:
    """Snap a target X coordinate strictly to the nearest speaker cluster.

    Guarantees the camera NEVER frames the dead empty space or table between two speakers.
    """
    if not clusters:
        return target_x
    return min(clusters, key=lambda c: abs(c - target_x))


# ── Full Timeline Sampling ───────────────────────────────────────────────────

def _analyze_clip_faces_sync(video_path: str) -> tuple[list[dict[str, Any]], list[float]]:
    """Sample the clip across time using YuNet deep learning face tracking.

    Returns:
        tuple: (samples_list, speaker_clusters_x)
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        logger.warning("Could not open video file for face tracking: %s", video_path)
        return [], []

    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0

    # Downscale resolution for fast, real-time neural inference (width 640)
    det_w = 640
    det_h = int(orig_h * (640.0 / orig_w))
    scale = float(det_w) / float(orig_w)

    yunet = _get_yunet_detector(det_w, det_h)

    # Fallback cascades if YuNet model unavailable
    cascades: list[Any] = []
    if yunet is None:
        for name in ["haarcascade_frontalface_alt2.xml", "haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"]:
            try:
                c = cv2.CascadeClassifier(cv2.data.haarcascades + name)
                if not c.empty():
                    cascades.append(c)
            except Exception:
                pass

    step = max(1, int(fps * 0.35))  # Sample ~3 times per second
    samples: list[dict[str, Any]] = []
    all_detected_xs: list[float] = []
    prev_gray_small = None
    frame_idx = 0

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % step == 0:
            t = frame_idx / fps
            small_bgr = cv2.resize(frame, (det_w, det_h), interpolation=cv2.INTER_LINEAR)
            gray_small = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY)

            if yunet is not None:
                faces = _detect_faces_yunet(small_bgr, yunet, orig_w, orig_h)
            else:
                faces = _detect_faces_haar_fallback(gray_small, scale, orig_h, cascades)

            if faces:
                for f in faces:
                    m_score = _detect_mouth_activity(gray_small, prev_gray_small, f["mouth_box"], scale)
                    f["mouth"] = m_score
                    all_detected_xs.append(f["cx"])

                # Rank detected faces by active mouth movement and face area
                max_area = max(f["area"] for f in faces) or 1.0
                faces.sort(
                    key=lambda item: (item["mouth"] * 2.5) + (item["area"] / max_area),
                    reverse=True
                )
                best = faces[0]
                samples.append({
                    "t": round(t, 2),
                    "cx": round(best["cx"], 1),
                    "cy": round(best["cy"], 1),
                    "w": round(best["w"], 1),
                    "h": round(best["h"], 1),
                    "eyes_y": round(best["eyes_y"], 1),
                    "mouth_y": round(best["mouth_y"], 1),
                    "faces": faces,
                    "mouth_score": round(best["mouth"], 2),
                })

            prev_gray_small = gray_small.copy()

        frame_idx += 1

    cap.release()

    clusters = _cluster_face_positions(all_detected_xs, min_sep=180.0)
    logger.info(
        "YuNet Face Analysis on %s: %d samples, %d speaker clusters at %s",
        Path(video_path).name,
        len(samples),
        len(clusters),
        [int(c) for c in clusters]
    )
    return samples, clusters


# ── Gameplay Sightline Tracking ──────────────────────────────────────────────

def _analyze_gameplay_action_sync(
    video_path: str,
    source_w: int,
    source_h: int
) -> list[dict[str, Any]]:
    """Sample gameplay frames to track main character sightline with HUD exclusion."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return []

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    step = max(1, int(fps * 0.4))

    samples: list[dict[str, Any]] = []
    prev_gray = None
    frame_idx = 0

    analysis_w = 480
    analysis_h = int(source_h * (480.0 / source_w)) if source_w > 0 else 270
    center_x_analysis = analysis_w / 2.0
    center_y_analysis = analysis_h * 0.55

    hud_mask = np.ones((analysis_h, analysis_w), dtype=np.float32)
    hud_mask[0:int(analysis_h * 0.28), 0:int(analysis_w * 0.24)] = 0.0
    hud_mask[0:int(analysis_h * 0.22), int(analysis_w * 0.76):] = 0.0
    hud_mask[int(analysis_h * 0.72):, 0:int(analysis_w * 0.28)] = 0.0
    hud_mask[int(analysis_h * 0.72):, int(analysis_w * 0.72):] = 0.0
    hud_mask[0:int(analysis_h * 0.08), :] = 0.0

    ys = np.arange(analysis_h)
    xs = np.arange(analysis_w)
    grid_x, grid_y = np.meshgrid(xs, ys)
    sigma_x = analysis_w * 0.22
    sigma_y = analysis_h * 0.25
    center_weight = np.exp(-(((grid_x - center_x_analysis) ** 2) / (2 * sigma_x ** 2) +
                             ((grid_y - center_y_analysis) ** 2) / (2 * sigma_y ** 2)))
    combined_weight = hud_mask * (center_weight + 0.15)

    scale_to_source = source_w / float(analysis_w) if analysis_w > 0 else 1.0
    deadzone_analysis = 35.0
    smooth_x = center_x_analysis

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % step == 0:
            t = frame_idx / fps
            small = cv2.resize(frame, (analysis_w, analysis_h))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            if prev_gray is not None:
                diff = cv2.absdiff(gray, prev_gray).astype(np.float32)
                weighted_diff = diff * combined_weight
                total_energy = float(np.sum(weighted_diff))
                if total_energy > 100.0:
                    target_x = float(np.sum(grid_x * weighted_diff) / total_energy)
                else:
                    target_x = center_x_analysis

                if abs(target_x - center_x_analysis) < deadzone_analysis:
                    target_x = center_x_analysis

                alpha = 0.30
                smooth_x = (alpha * target_x) + ((1.0 - alpha) * smooth_x)
                real_x = smooth_x * scale_to_source
                samples.append({
                    "t": round(t, 2),
                    "cx": round(real_x, 1),
                    "cy": round(source_h * 0.5, 1),
                    "w": 300,
                    "h": 300,
                    "eyes_y": round(source_h * 0.45, 1),
                })
            else:
                samples.append({
                    "t": round(t, 2),
                    "cx": round(source_w / 2.0, 1),
                    "cy": round(source_h * 0.5, 1),
                    "w": 300,
                    "h": 300,
                    "eyes_y": round(source_h * 0.45, 1),
                })

            prev_gray = gray

        frame_idx += 1

    cap.release()
    return samples


# ── Conversational Interjections & Speaker Splicing ──────────────────────────

INTERJECTION_WORDS = {
    "why", "why?", "what", "what?", "how", "how?", "who", "who?",
    "really", "really?", "wait", "wait?", "no", "no?", "yeah", "yeah?",
    "right", "right?", "huh", "huh?", "seriously", "seriously?", "where", "where?",
    "which", "which?", "when", "when?", "why's", "how's", "what's", "is it?", "how come?"
}


def _detect_interjection_intervals(
    words: list[dict],
    clip_start: float,
    clip_end: float
) -> list[tuple[float, float, str]]:
    """Detect conversational questions and rapid interjections in transcript."""
    intervals = []
    for i, w in enumerate(words):
        raw_word = str(w.get("word", "")).strip()
        clean = raw_word.lower().strip(".,!?:;\"'")
        w_start = float(w.get("start", 0.0)) - clip_start
        w_end = float(w.get("end", 0.0)) - clip_start

        is_interjection = (clean in INTERJECTION_WORDS) or raw_word.endswith("?")
        if is_interjection and (w_end - w_start) <= 2.5:
            phrase_start = w_start
            phrase_end = w_end
            phrase_text = raw_word

            j = i + 1
            while j < len(words) and j <= i + 2:
                next_w = words[j]
                next_start = float(next_w.get("start", 0.0)) - clip_start
                next_end = float(next_w.get("end", 0.0)) - clip_start
                if (next_start - phrase_end) < 0.4:
                    phrase_end = next_end
                    phrase_text += " " + str(next_w.get("word", ""))
                    j += 1
                else:
                    break

            cushioned_end = max(phrase_end + 1.2, phrase_start + 1.5)
            intervals.append((max(0.0, phrase_start - 0.15), min(clip_end - clip_start, cushioned_end), phrase_text))

    merged = []
    for s, e, text in intervals:
        if not merged:
            merged.append((s, e, text))
        else:
            prev_s, prev_e, prev_text = merged[-1]
            if s <= prev_e:
                merged[-1] = (prev_s, max(prev_e, e), prev_text + " / " + text)
            else:
                merged.append((s, e, text))
    return merged


# ── Smart Portrait Punch-In & Headroom Calculation ───────────────────────────

def _calculate_smart_portrait_crop(
    target_x: float,
    eyes_y: float,
    face_h: float,
    source_w: int,
    source_h: int
) -> tuple[int, int, int, int]:
    """Calculate 9:16 vertical crop with portrait punch-in and strict anti-legs exclusion.

    Framing rules:
    - Wide / Two-Shot (face_h <= 115):
      Punches in with crop_h in [520, 580] (2.0x zoom).
      Places eyes at ~26-27% from the top.
      Strictly clamps the bottom of the crop window so it NEVER exceeds the desk / waist line
      (max Y ~ 0.76 * source_h = 820px in 1080p). This completely eliminates legs, knees, folded trousers,
      chair wheels, and floor.
    - Medium Shot (115 < face_h <= 180):
      crop_h = 740 (~1.46x zoom), chest-up framing, clamping bottom to 0.90 * source_h.
    - Medium Close-up (180 < face_h <= 260):
      crop_h = 880 (~1.23x zoom), upper torso and head.
    - Close-up (face_h > 260):
      crop_h = source_h (1.0x full vertical height).
    """
    if face_h <= 115:
        crop_h = max(520, min(580, int(face_h * 5.5)))
        headroom_ratio = 0.27
        max_bottom = int(source_h * 0.76)  # Desk level (~820px in 1080p)
    elif face_h <= 180:
        crop_h = 740
        headroom_ratio = 0.26
        max_bottom = int(source_h * 0.90)  # Waist level (~972px in 1080p)
    elif face_h <= 260:
        crop_h = 880
        headroom_ratio = 0.25
        max_bottom = source_h
    else:
        crop_h = source_h
        headroom_ratio = 0.25
        max_bottom = source_h

    if crop_h % 2 != 0:
        crop_h -= 1
    crop_h = max(480, min(source_h, crop_h))

    crop_w = int(crop_h * (OUTPUT_WIDTH / OUTPUT_HEIGHT))
    if crop_w % 2 != 0:
        crop_w -= 1
    crop_w = max(270, min(source_w, crop_w))

    ideal_y = int(eyes_y - (headroom_ratio * crop_h))

    # Anti-legs enforcement: bottom edge must not penetrate into the floor/legs zone
    if (ideal_y + crop_h) > max_bottom:
        ideal_y = max_bottom - crop_h

    crop_y = max(0, min(ideal_y, source_h - crop_h))
    if crop_y % 2 != 0:
        crop_y -= 1
    crop_y = max(0, crop_y)

    ideal_x = int(target_x - (crop_w / 2.0))
    crop_x = max(0, min(ideal_x, source_w - crop_w))
    if crop_x % 2 != 0:
        crop_x -= 1
    crop_x = max(0, crop_x)

    return (crop_x, crop_y, crop_w, crop_h)


# ── Speaker Segmentation & Cluster Snapping ──────────────────────────────────

def _build_speaker_segments(
    samples: list[dict[str, Any]],
    total_duration: float,
    default_x: float,
    source_w: int,
    source_h: int,
    words: list[dict] | None = None,
    clip_start_time: float = 0.0,
    clusters: list[float] | None = None
) -> list[dict[str, Any]]:
    """Segment clip into continuous speaker cuts, strictly snapping to active speakers.

    Guarantees:
    1. In multi-speaker wide shots, the camera strictly snaps to active speaker clusters
       (e.g. Left Speaker X~550 or Right Speaker X~1350) and NEVER frames the dead center (legs/table).
    2. Hysteresis switching prevents flickering on brief pause/head turns (requires sustained
       speech for >= 1.0s to switch).
    3. Micro-cuts (< 0.8s) are merged into the adjacent primary shot.
    4. Conversational interjections ("Why?", "What?", "?") automatically trigger quick reaction cuts.
    """
    if not samples:
        crop_x, crop_y, crop_w, crop_h = _calculate_smart_portrait_crop(
            default_x, source_h * 0.35, 180, source_w, source_h
        )
        return [{
            "start": 0.0,
            "end": total_duration,
            "target_x": default_x,
            "crop_x": crop_x,
            "crop_y": crop_y,
            "crop_w": crop_w,
            "crop_h": crop_h
        }]

    # 1. Identify wide-shot clusters (frames with 2+ faces where face_h < 135)
    wide_xs: list[float] = []
    for s in samples:
        faces = s.get("faces", [])
        if len(faces) >= 2 and any(f["h"] < 135 for f in faces):
            for f in faces:
                if f["h"] < 135:
                    wide_xs.append(f["cx"])

    def cluster_1d(xs: list[float], min_dist: float = 280.0) -> list[float]:
        if not xs:
            return []
        sorted_xs = sorted(xs)
        c_list = [[sorted_xs[0]]]
        for x in sorted_xs[1:]:
            if x - c_list[-1][-1] < min_dist:
                c_list[-1].append(x)
            else:
                c_list.append([x])
        return [float(np.median(c)) for c in c_list if len(c) >= max(2, int(len(xs) * 0.04))]

    wide_clusters = cluster_1d(wide_xs, min_dist=280.0)
    if not wide_clusters and clusters and len(clusters) >= 2:
        wide_clusters = [c for c in clusters]

    current_target_x: float | None = None
    current_eyes_y = source_h * 0.35
    current_face_h = 160.0
    seg_start = 0.0

    raw_segments: list[dict[str, Any]] = []
    pending_switch_target: float | None = None
    pending_switch_count = 0
    REQUIRED_SWITCH_SAMPLES = 3  # ~1.0 second of sustained speech to switch speakers in a wide shot

    for s in samples:
        t = s["t"]
        faces = s.get("faces", [])
        if not faces:
            continue

        is_wide = (len(faces) >= 2) and any(f["h"] < 135 for f in faces)

        if is_wide and len(wide_clusters) >= 2:
            spk_left = min(wide_clusters)
            spk_right = max(wide_clusters)

            left_face = min(faces, key=lambda f: abs(f["cx"] - spk_left))
            right_face = min(faces, key=lambda f: abs(f["cx"] - spk_right))

            m_left = left_face.get("mouth", 0.0)
            m_right = right_face.get("mouth", 0.0)

            if current_target_x is None:
                target_cluster = spk_left if m_left >= m_right else spk_right
                chosen_face = left_face if target_cluster == spk_left else right_face
            else:
                curr_dist_left = abs(current_target_x - spk_left)
                curr_dist_right = abs(current_target_x - spk_right)
                on_left = curr_dist_left < curr_dist_right

                other_cluster = spk_right if on_left else spk_left
                other_face = right_face if on_left else left_face
                curr_face = left_face if on_left else right_face

                # Does the other speaker have sustained speech?
                if other_face.get("mouth", 0.0) > (curr_face.get("mouth", 0.0) + 10.0) and other_face.get("mouth", 0.0) > 22.0:
                    if pending_switch_target == other_cluster:
                        pending_switch_count += 1
                    else:
                        pending_switch_target = other_cluster
                        pending_switch_count = 1
                else:
                    pending_switch_count = max(0, pending_switch_count - 1)

                if pending_switch_count >= REQUIRED_SWITCH_SAMPLES:
                    target_cluster = other_cluster
                    chosen_face = other_face
                    pending_switch_count = 0
                else:
                    target_cluster = spk_left if on_left else spk_right
                    chosen_face = curr_face

            frame_target_x = target_cluster
            frame_eyes_y = chosen_face["eyes_y"]
            frame_face_h = chosen_face["h"]
        else:
            best_face = faces[0]
            frame_target_x = best_face["cx"]
            frame_eyes_y = best_face["eyes_y"]
            frame_face_h = best_face["h"]
            pending_switch_count = 0

        if current_target_x is None:
            current_target_x = frame_target_x
            current_eyes_y = frame_eyes_y
            current_face_h = frame_face_h
            seg_start = t
            continue

        # Camera cut if target jumps by > 180px
        if abs(frame_target_x - current_target_x) > 180.0:
            raw_segments.append({
                "start": seg_start,
                "end": t,
                "target_x": current_target_x,
                "eyes_y": current_eyes_y,
                "face_h": current_face_h,
            })
            seg_start = t
            current_target_x = frame_target_x
            current_eyes_y = frame_eyes_y
            current_face_h = frame_face_h
        else:
            current_eyes_y = (0.2 * frame_eyes_y) + (0.8 * current_eyes_y)
            current_face_h = (0.2 * frame_face_h) + (0.8 * current_face_h)

    if current_target_x is not None:
        raw_segments.append({
            "start": seg_start,
            "end": total_duration,
            "target_x": current_target_x,
            "eyes_y": current_eyes_y,
            "face_h": current_face_h,
        })

    # Merge micro-cuts (< 0.8s) into adjacent segment to prevent jitter
    merged_segs: list[dict[str, Any]] = []
    for seg in raw_segments:
        if not merged_segs:
            merged_segs.append(seg)
        else:
            if (seg["end"] - seg["start"]) < 0.8:
                merged_segs[-1]["end"] = seg["end"]
            else:
                merged_segs.append(seg)

    # Splice in transcript interjections if available
    if len(wide_clusters) >= 2 and words:
        spk_a = min(wide_clusters)
        spk_b = max(wide_clusters)
        ints = _detect_interjection_intervals(
            words,
            clip_start_time,
            clip_start_time + total_duration
        )
        for int_s, int_e, int_text in ints:
            prev_x = default_x
            for seg in merged_segs:
                if seg["start"] <= int_s < seg["end"]:
                    prev_x = seg["target_x"]
                    break
            other_x = spk_b if abs(prev_x - spk_a) < abs(prev_x - spk_b) else spk_a
            new_list: list[dict[str, Any]] = []
            for seg in merged_segs:
                if seg["end"] <= int_s or seg["start"] >= int_e:
                    new_list.append(seg)
                else:
                    if seg["start"] < int_s:
                        new_list.append({
                            "start": seg["start"],
                            "end": int_s,
                            "target_x": seg["target_x"],
                            "eyes_y": seg["eyes_y"],
                            "face_h": seg["face_h"]
                        })
                    new_list.append({
                        "start": max(seg["start"], int_s),
                        "end": min(seg["end"], int_e),
                        "target_x": other_x,
                        "eyes_y": seg["eyes_y"],
                        "face_h": seg["face_h"]
                    })
                    if seg["end"] > int_e:
                        new_list.append({
                            "start": int_e,
                            "end": seg["end"],
                            "target_x": seg["target_x"],
                            "eyes_y": seg["eyes_y"],
                            "face_h": seg["face_h"]
                        })
            merged_segs = new_list

    final_segments: list[dict[str, Any]] = []
    for seg in merged_segs:
        if (seg["end"] - seg["start"]) < 0.05:
            continue
        cx, cy, cw, ch = _calculate_smart_portrait_crop(
            seg["target_x"],
            seg["eyes_y"],
            seg["face_h"],
            source_w,
            source_h
        )
        final_segments.append({
            "start": round(seg["start"], 2),
            "end": round(seg["end"], 2),
            "target_x": round(seg["target_x"], 1),
            "crop_x": cx,
            "crop_y": cy,
            "crop_w": cw,
            "crop_h": ch
        })

    return final_segments


def _build_crop_expressions(
    segments: list[dict[str, Any]]
) -> tuple[str, str, str, str, int, int, int, int]:
    """Build dynamic FFmpeg crop expressions (w, h, x, y) for speaker switching."""
    if not segments:
        return ("606", "1080", "656", "0", 656, 0, 606, 1080)

    if len(segments) == 1:
        s0 = segments[0]
        return (
            str(s0["crop_w"]),
            str(s0["crop_h"]),
            str(s0["crop_x"]),
            str(s0["crop_y"]),
            s0["crop_x"],
            s0["crop_y"],
            s0["crop_w"],
            s0["crop_h"]
        )

    w_expr = str(segments[-1]["crop_w"])
    h_expr = str(segments[-1]["crop_h"])
    x_expr = str(segments[-1]["crop_x"])
    y_expr = str(segments[-1]["crop_y"])

    for i in range(len(segments) - 2, -1, -1):
        cut_t = round(segments[i]["end"], 2)
        w_expr = f"if(lt(t\\,{cut_t})\\,{segments[i]['crop_w']}\\,{w_expr})"
        h_expr = f"if(lt(t\\,{cut_t})\\,{segments[i]['crop_h']}\\,{h_expr})"
        x_expr = f"if(lt(t\\,{cut_t})\\,{segments[i]['crop_x']}\\,{x_expr})"
        y_expr = f"if(lt(t\\,{cut_t})\\,{segments[i]['crop_y']}\\,{y_expr})"

    first = segments[0]
    return (w_expr, h_expr, x_expr, y_expr, first["crop_x"], first["crop_y"], first["crop_w"], first["crop_h"])


# ── Streamer PiP Reframing ───────────────────────────────────────────────────

async def _reframe_streamer_pip(
    input_path: str,
    output_path: str,
    source_width: int,
    source_height: int,
    facecam_box: tuple[int, int, int, int],
    facecam_corner: str,
    pip_size: int = 280,
    pip_margin: int = 30,
    pip_border: int = 4,
    progress_callback: Callable[[float], Any] | None = None,
) -> tuple[str, int, int, int, int]:
    """Reframe a streaming clip: gameplay fills 9:16 frame, facecam as PiP bubble overlay.

    Strategy:
    1. Identify the gameplay region (the area OUTSIDE the facecam box)
    2. Smart-crop gameplay to fill 1080x1920 (center of non-facecam area)
    3. Extract facecam region and scale to PiP bubble
    4. Overlay PiP in top-right corner with rounded border
    5. Audio is passed through untouched (streamer voice + game audio are premixed)
    """
    input_file = Path(input_path)
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    cam_x, cam_y, cam_w, cam_h = facecam_box

    # Determine gameplay crop region — exclude the facecam area
    # For top-right/bottom-right cams: gameplay is the left portion
    # For top-left/bottom-left cams: gameplay is the right portion
    # We take the largest rectangular region that excludes the cam
    if "right" in facecam_corner:
        gp_x = 0
        gp_w = cam_x  # everything to the left of facecam
    else:
        gp_x = cam_x + cam_w  # everything to the right of facecam
        gp_w = source_width - gp_x

    # If the gameplay region is too narrow (cam takes <35% width), use full frame
    # (the PiP overlay on top is acceptable since we're re-compositing anyway)
    if gp_w < source_width * 0.55:
        gp_x = 0
        gp_w = source_width

    gp_y = 0
    gp_h = source_height

    # Ensure even dimensions
    if gp_w % 2 != 0:
        gp_w -= 1
    if gp_h % 2 != 0:
        gp_h -= 1

    # PiP dimensions — square-ish with even dims
    pip_w = pip_size
    pip_h = pip_size
    if pip_w % 2 != 0:
        pip_w -= 1
    if pip_h % 2 != 0:
        pip_h -= 1

    # PiP position: top-right with margin
    pip_overlay_x = OUTPUT_WIDTH - pip_w - pip_margin
    pip_overlay_y = pip_margin

    # FFmpeg filter_complex:
    # [0:v] -> crop gameplay -> scale to 1080x1920 -> [gameplay]
    # [0:v] -> crop facecam -> scale to pip_size -> round corners + border -> [cam]
    # [gameplay][cam] -> overlay -> [out]
    encoder_name = detect_best_encoder()
    enc_args = get_encoder_args(encoder_name)
    nv12_post = ",format=nv12" if encoder_name == "h264_qsv" else ""

    # Rounded corner mask for the PiP (radius = 20% of pip size)
    corner_r = max(10, pip_w // 5)

    filter_complex = (
        # Crop and scale gameplay to fill 9:16
        f"[0:v]crop={gp_w}:{gp_h}:{gp_x}:{gp_y},"
        f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:flags=lanczos[gameplay];"

        # Crop facecam region, scale to PiP size
        f"[0:v]crop={cam_w}:{cam_h}:{cam_x}:{cam_y},"
        f"scale={pip_w}:{pip_h}:flags=lanczos[cam_raw];"

        # Create a rounded rectangle mask for the PiP
        f"color=black:{pip_w}x{pip_h}:d=1[mask_bg];"
        f"[mask_bg]geq=lum='if(gt(abs(X-{pip_w/2}),{pip_w/2 - corner_r})*gt(abs(Y-{pip_h/2}),{pip_h/2 - corner_r}),"
        f"if(lte(hypot(abs(X-{pip_w/2})-{pip_w/2 - corner_r},abs(Y-{pip_h/2})-{pip_h/2 - corner_r}),{corner_r}),255,0),255)'[mask];"

        # Apply mask to cam
        f"[cam_raw][mask]alphamerge[cam_masked];"

        # White border circle behind the cam for a clean look
        f"color=white@0.9:{pip_w + pip_border * 2}x{pip_h + pip_border * 2}:d=1,"
        f"format=yuva420p[border_bg];"
        f"[border_bg]geq="
        f"lum='255':"
        f"a='if(gt(abs(X-{(pip_w + pip_border * 2) / 2}),{(pip_w + pip_border * 2) / 2 - corner_r - pip_border})*"
        f"gt(abs(Y-{(pip_h + pip_border * 2) / 2}),{(pip_h + pip_border * 2) / 2 - corner_r - pip_border}),"
        f"if(lte(hypot(abs(X-{(pip_w + pip_border * 2) / 2})-{(pip_w + pip_border * 2) / 2 - corner_r - pip_border},"
        f"abs(Y-{(pip_h + pip_border * 2) / 2})-{(pip_h + pip_border * 2) / 2 - corner_r - pip_border}),{corner_r + pip_border}),255,0),255)'"
        f"[border_mask];"

        # Overlay cam on border
        f"[border_mask][cam_masked]overlay={pip_border}:{pip_border}:format=auto[pip];"

        # Overlay PiP on gameplay
        f"[gameplay][pip]overlay={pip_overlay_x - pip_border}:{pip_overlay_y - pip_border}:format=auto{nv12_post}[out]"
    )

    cmd = [
        FFMPEG_PATH,
        "-y",
        "-i", str(input_file),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-map", "0:a?",
        *enc_args,
        "-c:a", "copy",
        str(out_file),
    ]

    logger.info(
        "Streamer PiP reframe: gameplay=(%d,%d,%d,%d) cam=(%d,%d,%d,%d) pip=%dx%d corner=%s",
        gp_x, gp_y, gp_w, gp_h,
        cam_x, cam_y, cam_w, cam_h,
        pip_w, pip_h,
        facecam_corner,
    )

    cap = cv2.VideoCapture(str(input_file))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1
    clip_dur = frame_count / fps
    cap.release()

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"FFmpeg not found at '{FFMPEG_PATH}'.") from exc

    stderr_chunks: list[str] = []
    line_buffer = ""
    time_regex = re.compile(r"time=(\d{2}):(\d{2}):(\d{2}\.\d+)")

    async def notify_progress(pct: float) -> None:
        if progress_callback is None:
            return
        clamped = max(0.0, min(100.0, float(pct)))
        try:
            if inspect.iscoroutinefunction(progress_callback):
                await progress_callback(clamped)
            else:
                progress_callback(clamped)
        except Exception:
            pass

    while True:
        chunk = await proc.stderr.read(256)
        if not chunk:
            break
        decoded = chunk.decode("utf-8", errors="replace")
        stderr_chunks.append(decoded)
        line_buffer += decoded

        while "\r" in line_buffer or "\n" in line_buffer:
            if "\r" in line_buffer:
                line, line_buffer = line_buffer.split("\r", 1)
            else:
                line, line_buffer = line_buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            match = time_regex.search(line)
            if match and clip_dur > 0:
                h = float(match.group(1))
                m = float(match.group(2))
                s = float(match.group(3))
                current = h * 3600 + m * 60 + s
                pct = min(99.0, (current / clip_dur) * 100.0)
                await notify_progress(pct)

    await proc.wait()

    if proc.returncode != 0:
        err_msg = "".join(stderr_chunks)
        logger.error("Streamer PiP FFmpeg failed: %s", err_msg[-500:])
        raise RuntimeError(f"FFmpeg streamer PiP failed (exit {proc.returncode}): {err_msg[-300:]}")

    await notify_progress(100.0)
    # Return gameplay crop coords for DB storage
    return (str(out_file), gp_x, gp_y, gp_w, gp_h)


# ── Main Reframe Entrypoint ──────────────────────────────────────────────────

async def reframe_clip(
    input_path: str,
    output_path: str,
    source_width: int,
    source_height: int,
    crop_x: int = -1,
    crop_y: int = -1,
    gameplay_mode: bool = False,
    framing_mode: str = "crop",
    words: list[dict] | None = None,
    clip_start_time: float = 0.0,
    progress_callback: Callable[[float], Any] | None = None,
    stream_layout: dict | None = None,
) -> tuple[str, int, int, int, int]:
    """Reframe horizontal clip to 9:16 vertical (1080x1920) with YuNet neural tracking.

    If stream_layout is provided and layout=="streaming", uses Streamer PiP mode:
    gameplay fills the frame with facecam as a PiP overlay.
    """
    input_file = Path(input_path)
    if not input_file.is_file():
        raise FileNotFoundError(f"Input clip not found: {input_path}")

    if source_width <= 0 or source_height <= 0:
        cap = cv2.VideoCapture(str(input_file))
        if cap.isOpened():
            source_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            source_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()

    if source_width <= 0 or source_height <= 0:
        source_width = 1920
        source_height = 1080

    # ── Streamer PiP Branch ──────────────────────────────────────────────
    if (
        framing_mode == "streamer_pip"
        or (stream_layout and stream_layout.get("layout") == "streaming")
    ):
        sl = stream_layout or {}
        facecam_box = sl.get("facecam_box")
        facecam_corner = sl.get("facecam_corner", "top_right")

        if facecam_box and len(facecam_box) == 4:
            logger.info("Routing to Streamer PiP reframe (corner=%s)", facecam_corner)
            return await _reframe_streamer_pip(
                input_path=input_path,
                output_path=output_path,
                source_width=source_width,
                source_height=source_height,
                facecam_box=tuple(facecam_box),
                facecam_corner=facecam_corner,
                progress_callback=progress_callback,
            )
        else:
            logger.warning(
                "Streamer PiP requested but no valid facecam_box — falling back to smart crop"
            )

    target_ratio = OUTPUT_WIDTH / OUTPUT_HEIGHT
    default_crop_h = source_height
    default_crop_w = int(default_crop_h * target_ratio)
    if default_crop_w % 2 != 0:
        default_crop_w -= 1
    default_x = (source_width - default_crop_w) // 2
    default_y = 0

    final_x = default_x
    final_y = default_y
    crop_w = default_crop_w
    crop_h = default_crop_h

    # Manual user override check: only applies if framing_mode is explicitly 'manual'
    if crop_x >= 0 and framing_mode == "manual":
        logger.info("Using manual crop override: (%d, %d)", crop_x, crop_y if crop_y >= 0 else final_y)
        final_x = max(0, min(crop_x, source_width - default_crop_w))
        if final_x % 2 != 0:
            final_x -= 1
        w_expr = str(default_crop_w)
        h_expr = str(default_crop_h)
        x_expr = str(final_x)
        y_expr = str(final_y)
    else:
        loop = asyncio.get_running_loop()
        clusters = []

        if gameplay_mode:
            logger.info("Applying gameplay character & action sightline tracking with HUD masking...")
            try:
                samples = await loop.run_in_executor(
                    None,
                    _analyze_gameplay_action_sync,
                    str(input_file),
                    source_width,
                    source_height
                )
            except Exception as gp_err:
                logger.warning("Gameplay action tracking failed: %s", gp_err)
                samples = []
        else:
            try:
                samples, clusters = await loop.run_in_executor(
                    None,
                    _analyze_clip_faces_sync,
                    str(input_file)
                )
            except Exception as face_err:
                logger.warning("YuNet face tracking error on %s: %s", input_path, face_err)
                samples, clusters = [], []

        cap = cv2.VideoCapture(str(input_file))
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1
        clip_dur = frame_count / fps
        cap.release()

        segments = _build_speaker_segments(
            samples=samples,
            total_duration=clip_dur,
            default_x=float(source_width / 2.0),
            source_w=source_width,
            source_h=source_height,
            words=words,
            clip_start_time=clip_start_time,
            clusters=clusters,
        )

        w_expr, h_expr, x_expr, y_expr, final_x, final_y, crop_w, crop_h = _build_crop_expressions(segments)
        logger.info("Generated %d speaker segment(s) with smart portrait headroom", len(segments))

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    encoder_name = detect_best_encoder()
    enc_args = get_encoder_args(encoder_name)

    if framing_mode == "blur_pad":
        logger.info("Applying 9:16 Blurred Background Padding canvas reframe for %s", input_file.name)
        nv12_post = ",format=nv12" if encoder_name == "h264_qsv" else ""
        filter_spec = (
            f"[0:v]scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={OUTPUT_WIDTH}:{OUTPUT_HEIGHT},boxblur=25:5[bg];"
            f"[0:v]scale={OUTPUT_WIDTH}:-2:flags=lanczos[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2{nv12_post}"
        )
        cmd = [
            FFMPEG_PATH,
            "-y",
            "-i", str(input_file),
            "-filter_complex", filter_spec,
            *enc_args,
            "-c:a", "copy",
            str(out_file)
        ]
        final_x, final_y = 0, 0
    else:
        # Dynamic portrait punch-in crop & high-quality Lanczos scale to 1080x1920
        nv12_post = ",format=nv12" if encoder_name == "h264_qsv" else ""
        vf_filter = (
            f"crop=w='{w_expr}':h='{h_expr}':x='{x_expr}':y='{y_expr}',"
            f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:flags=lanczos{nv12_post}"
        )
        cmd = [
            FFMPEG_PATH,
            "-y",
            "-i", str(input_file),
            "-vf", vf_filter,
            *enc_args,
            "-c:a", "copy",
            str(out_file)
        ]

    logger.info("Executing reframe (%s) for %s", framing_mode, out_file.name)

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
        except Exception:
            pass

    time_regex = re.compile(r"time=(\d{2}):(\d{2}):(\d{2}\.\d+)")

    while True:
        chunk = await proc.stderr.read(256)
        if not chunk:
            break
        decoded = chunk.decode("utf-8", errors="replace")
        stderr_chunks.append(decoded)
        line_buffer += decoded

        while "\r" in line_buffer or "\n" in line_buffer:
            if "\r" in line_buffer:
                line, line_buffer = line_buffer.split("\r", 1)
            else:
                line, line_buffer = line_buffer.split("\n", 1)

            line = line.strip()
            if not line:
                continue

            match = time_regex.search(line)
            if match and clip_dur > 0:
                hours = float(match.group(1))
                minutes = float(match.group(2))
                seconds = float(match.group(3))
                current_time = hours * 3600.0 + minutes * 60.0 + seconds
                pct = min(99.0, (current_time / clip_dur) * 100.0)
                await notify_progress(pct)

    await proc.wait()

    if proc.returncode != 0:
        err_msg = "".join(stderr_chunks)
        raise RuntimeError(f"FFmpeg reframe failed (exit code {proc.returncode}): {err_msg}")

    await notify_progress(100.0)
    return (str(out_file), final_x, final_y, crop_w, crop_h)
