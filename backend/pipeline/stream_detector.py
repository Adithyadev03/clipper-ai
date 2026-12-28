"""Stream layout detector — identifies streaming clips (facecam + gameplay) vs pure gameplay vs podcast.

Samples frames across the video and uses YuNet face detection to find persistent
facecam overlays in fixed corner regions. Streaming clips typically have a facecam
in one corner (top-right, top-left, bottom-left, bottom-right) covering 5-25% of
the frame, present in >60% of sampled frames at a consistent position.
"""

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import STORAGE_DIR

logger = logging.getLogger(__name__)

YUNET_MODEL_PATH = STORAGE_DIR / "face_detection_yunet_2023mar.onnx"

# Corner quadrant definitions for streamer webcams
# Streamer webcams are tucked into extreme corners (<28% width from edges, <38% height)
CORNER_REGIONS = {
    "top_left":     (0.00, 0.00, 0.28, 0.38),
    "top_right":    (0.72, 0.00, 1.00, 0.38),
    "bottom_left":  (0.00, 0.62, 0.28, 1.00),
    "bottom_right": (0.72, 0.62, 1.00, 1.00),
}


def _get_yunet_detector(width: int, height: int) -> Any | None:
    """Create a YuNet face detector instance."""
    if not hasattr(cv2, "FaceDetectorYN"):
        return None
    if not YUNET_MODEL_PATH.is_file() or YUNET_MODEL_PATH.stat().st_size < 10000:
        return None
    try:
        return cv2.FaceDetectorYN.create(
            model=str(YUNET_MODEL_PATH),
            config="",
            input_size=(width, height),
            score_threshold=0.55,
            nms_threshold=0.30,
            top_k=5000,
        )
    except Exception as e:
        logger.warning("Could not initialize YuNet for stream detection: %s", e)
        return None


def _detect_faces_in_frame(
    bgr_frame: np.ndarray,
    detector: Any,
) -> list[dict[str, float]]:
    """Run YuNet on a single frame and return face bounding boxes in pixel coords."""
    h, w = bgr_frame.shape[:2]
    detector.setInputSize((w, h))
    _, raw = detector.detect(bgr_frame)

    if raw is None or len(raw) == 0:
        return []

    faces = []
    for f in raw:
        conf = float(f[14])
        if conf < 0.55:
            continue
        fx, fy, fw, fh = float(f[0]), float(f[1]), float(f[2]), float(f[3])
        if fw < 20 or fh < 20:
            continue
        faces.append({
            "x": fx, "y": fy, "w": fw, "h": fh,
            "cx": fx + fw / 2.0,
            "cy": fy + fh / 2.0,
            "conf": conf,
            "area": fw * fh,
        })
    return faces


def _face_in_corner(
    face: dict[str, float],
    frame_w: int,
    frame_h: int,
) -> str | None:
    """Check if a face center falls within a corner quadrant. Returns corner name or None."""
    cx_frac = face["cx"] / frame_w
    cy_frac = face["cy"] / frame_h

    for corner_name, (x0, y0, x1, y1) in CORNER_REGIONS.items():
        if x0 <= cx_frac <= x1 and y0 <= cy_frac <= y1:
            return corner_name
    return None


def _estimate_facecam_box(
    face_detections: list[dict],
    frame_w: int,
    frame_h: int,
) -> tuple[int, int, int, int]:
    """Estimate the facecam overlay bounding box from clustered face detections.

    The facecam region is typically larger than the face itself — it includes the
    streamer's upper body/background. We expand the median face box by ~2.5x and
    snap to corner edges.
    """
    xs = [d["x"] for d in face_detections]
    ys = [d["y"] for d in face_detections]
    ws = [d["w"] for d in face_detections]
    hs = [d["h"] for d in face_detections]

    med_x = float(np.median(xs))
    med_y = float(np.median(ys))
    med_w = float(np.median(ws))
    med_h = float(np.median(hs))

    # Facecam is usually ~2.5-3.5x the face size
    expand = 2.8
    cam_w = int(med_w * expand)
    cam_h = int(med_h * expand)
    cam_x = int(med_x + med_w / 2 - cam_w / 2)
    cam_y = int(med_y + med_h / 2 - cam_h / 2)

    # Clamp to frame
    cam_x = max(0, cam_x)
    cam_y = max(0, cam_y)
    cam_w = min(cam_w, frame_w - cam_x)
    cam_h = min(cam_h, frame_h - cam_y)

    # Snap to nearest corner edge for cleaner extraction
    # If cam is in top-right, snap right edge to frame edge, etc.
    cx_frac = (cam_x + cam_w / 2) / frame_w
    cy_frac = (cam_y + cam_h / 2) / frame_h

    if cx_frac > 0.5:  # Right side
        cam_w = frame_w - cam_x
    else:  # Left side
        cam_w = cam_x + cam_w
        cam_x = 0

    if cy_frac > 0.5:  # Bottom
        cam_h = frame_h - cam_y
    else:  # Top
        cam_h = cam_y + cam_h
        cam_y = 0

    # Minimum sensible size (at least 10% of frame)
    cam_w = max(cam_w, int(frame_w * 0.10))
    cam_h = max(cam_h, int(frame_h * 0.10))

    # Even dimensions for FFmpeg
    if cam_w % 2 != 0:
        cam_w -= 1
    if cam_h % 2 != 0:
        cam_h -= 1

    return (cam_x, cam_y, cam_w, cam_h)


def detect_stream_layout(video_path: str, num_samples: int = 25) -> dict[str, Any]:
    """Analyze a video to determine if it's a streaming clip with facecam overlay.

    Samples `num_samples` frames evenly across the video, runs YuNet face detection,
    and checks for a persistent face in a fixed corner region.

    Returns:
        dict with keys:
            layout: "streaming" | "gameplay" | "podcast"
            facecam_box: (x, y, w, h) | None — pixel coords of the facecam region
            facecam_corner: "top_right" | "top_left" | ... | None
            confidence: float (0.0–1.0)
    """
    result = {
        "layout": "podcast",  # default fallback
        "facecam_box": None,
        "facecam_corner": None,
        "confidence": 0.0,
    }

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        logger.warning("Stream detector: could not open %s", video_path)
        return result

    frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
    frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0

    if total_frames < 10:
        cap.release()
        return result

    # Downscale for faster detection
    det_w = 640
    det_h = int(frame_h * (640.0 / frame_w))
    sx = frame_w / float(det_w)
    sy = frame_h / float(det_h)

    yunet = _get_yunet_detector(det_w, det_h)
    if yunet is None:
        cap.release()
        logger.warning("Stream detector: YuNet unavailable, skipping stream detection")
        return result

    # Sample frames evenly across the video
    sample_indices = np.linspace(
        int(total_frames * 0.05),  # skip first 5%
        int(total_frames * 0.95),  # skip last 5%
        num_samples,
        dtype=int,
    )

    # Track corner face detections: corner_name -> list of face dicts
    corner_hits: dict[str, list[dict]] = {k: [] for k in CORNER_REGIONS}
    total_sampled = 0
    center_face_count = 0  # faces NOT in corners (podcast indicator)
    multi_face_count = 0   # frames with >= 2 faces (podcast/interview indicator)

    for frame_idx in sample_indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_idx))
        ret, frame = cap.read()
        if not ret:
            continue

        total_sampled += 1
        small = cv2.resize(frame, (det_w, det_h), interpolation=cv2.INTER_LINEAR)
        faces = _detect_faces_in_frame(small, yunet)

        if len(faces) >= 2:
            multi_face_count += 1

        for face in faces:
            # Scale back to original resolution
            orig_face = {
                "x": face["x"] * sx,
                "y": face["y"] * sy,
                "w": face["w"] * sx,
                "h": face["h"] * sy,
                "cx": face["cx"] * sx,
                "cy": face["cy"] * sy,
                "conf": face["conf"],
                "area": face["area"] * sx * sy,
            }

            corner = _face_in_corner(orig_face, frame_w, frame_h)
            if corner:
                corner_hits[corner].append(orig_face)
            else:
                center_face_count += 1

    cap.release()

    if total_sampled == 0:
        return result

    # Multi-person conversation check: if >= 25% of sampled frames have 2+ faces, it's a podcast/interview
    multi_face_ratio = multi_face_count / total_sampled
    if multi_face_ratio >= 0.25:
        logger.info(
            "Stream detection: rejected streaming layout due to multi-face presence (%.1f%% of frames have 2+ faces -> podcast)",
            multi_face_ratio * 100.0
        )
        result["layout"] = "podcast"
        result["confidence"] = round(multi_face_ratio, 2)
        return result

    # Check if multiple corners have faces (e.g. hosts on opposite sides of wide table)
    corners_with_faces = sum(1 for hits in corner_hits.values() if len(hits) >= max(2, int(total_sampled * 0.20)))
    if corners_with_faces >= 2:
        logger.info(
            "Stream detection: rejected streaming layout because faces appear across %d distinct corners (multi-speaker studio shot)",
            corners_with_faces
        )
        result["layout"] = "podcast"
        result["confidence"] = 0.85
        return result

    # Analyze corner consistency
    best_corner = None
    best_corner_count = 0
    best_corner_faces: list[dict] = []

    for corner_name, faces in corner_hits.items():
        if len(faces) > best_corner_count:
            best_corner_count = len(faces)
            best_corner = corner_name
            best_corner_faces = faces

    # A streaming clip needs a face in the SAME corner in >50% of samples
    corner_ratio = best_corner_count / total_sampled if total_sampled > 0 else 0.0

    # Also check positional consistency — face positions shouldn't wander too much
    position_consistent = False
    if best_corner_faces and len(best_corner_faces) >= 3:
        cxs = [f["cx"] for f in best_corner_faces]
        cys = [f["cy"] for f in best_corner_faces]
        cx_std = float(np.std(cxs))
        cy_std = float(np.std(cys))
        # If the face position varies by less than 15% of frame, it's consistent
        position_consistent = (cx_std < frame_w * 0.15) and (cy_std < frame_h * 0.15)

    # Also check the facecam area — should be <30% of total frame
    if best_corner_faces:
        avg_area = float(np.mean([f["area"] for f in best_corner_faces]))
        frame_area = frame_w * frame_h
        area_ratio = avg_area / frame_area
    else:
        area_ratio = 0.0

    # Decision logic
    is_streaming = (
        corner_ratio >= 0.50
        and position_consistent
        and best_corner is not None
        and area_ratio < 0.08  # face area < 8% of frame (facecam face, not main subject)
    )

    if is_streaming:
        facecam_box = _estimate_facecam_box(best_corner_faces, frame_w, frame_h)
        confidence = min(1.0, corner_ratio * 1.2)  # boost slightly

        result["layout"] = "streaming"
        result["facecam_box"] = facecam_box
        result["facecam_corner"] = best_corner
        result["confidence"] = round(confidence, 3)

        logger.info(
            "Stream detected: layout=streaming, corner=%s, facecam_box=%s, "
            "confidence=%.2f (corner_ratio=%.2f, pos_consistent=%s, area_ratio=%.4f)",
            best_corner,
            facecam_box,
            confidence,
            corner_ratio,
            position_consistent,
            area_ratio,
        )
    else:
        # Distinguish gameplay from podcast:
        # If center faces are rare (<20% of samples), it's likely gameplay
        center_ratio = center_face_count / total_sampled if total_sampled > 0 else 0.0
        if center_ratio < 0.20 and corner_ratio < 0.30:
            result["layout"] = "gameplay"
        else:
            result["layout"] = "podcast"

        result["confidence"] = round(1.0 - corner_ratio, 3)
        logger.info(
            "Stream detection: layout=%s (corner_ratio=%.2f, center_ratio=%.2f, "
            "pos_consistent=%s)",
            result["layout"],
            corner_ratio,
            center_ratio,
            position_consistent,
        )

    return result
