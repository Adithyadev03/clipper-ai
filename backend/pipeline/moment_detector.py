"""Moment detection module using OpenAI LLM or heuristic fallback."""

import asyncio
import inspect
import json
import logging
import re
from typing import Any, Callable

from openai import AsyncOpenAI

from backend.config import MAX_CLIPS_PER_VIDEO, OPENAI_API_KEY, OPENAI_MODEL
from backend.models import DetectedMoment
from backend.pipeline.hook_analyzer import analyze_hook, clean_hook_text

logger = logging.getLogger(__name__)

# Descriptions for clipping modes to guide LLM detection
MODE_DESCRIPTIONS = {
    "funny": (
        "Focus on comedic timing, punchlines, jokes, humorous banter, funny anecdotes, "
        "laughter, ironic situations, and relatable fails that provoke laughter."
    ),
    "interesting": (
        "Focus on fascinating facts, surprising or counter-intuitive revelations, rare trivia, "
        "mind-blowing insights, and thought-provoking discussions that spark curiosity."
    ),
    "educational": (
        "Focus on actionable advice, clear step-by-step frameworks, useful tips, concise "
        "explanations of complex concepts, and practical takeaways."
    ),
    "motivational": (
        "Focus on inspiring speeches, overcoming adversity, relentless work ethic, grit, "
        "mindset shifts, empowerment, and powerful emotional calls to action."
    ),
    "controversial": (
        "Focus on hot takes, bold contrarian opinions, intense debates, challenging common myths, "
        "and polarizing viewpoints that provoke strong discussion and comments."
    ),
    "gameplay": (
        "Focus on high-intensity gaming action, combat climax, clutch moments, boss encounters, "
        "explosive audio drops, and skillful character maneuvering."
    ),
    "best_overall": (
        "Focus on the most engaging, viral, high-energy, and memorable moments with strong hooks, "
        "emotional resonance, and high viewer retention value."
    ),
}

# Mode-specific keywords for heuristic detection
MODE_KEYWORDS = {
    "funny": [
        "haha", "laugh", "joke", "funny", "hilarious", "ridiculous", "crazy",
        "absurd", "ironic", "silly", "lol", "smiling", "comedy", "embarrassing"
    ],
    "interesting": [
        "secret", "actually", "imagine", "truth", "discover", "fact", "fascinating",
        "unknown", "mind-blowing", "realize", "shocking", "rare", "hidden", "mystery",
        "turns out", "research", "science"
    ],
    "educational": [
        "how to", "step", "reason", "because", "tip", "rule", "learn", "teach",
        "understand", "method", "strategy", "technique", "key", "example", "principle",
        "framework", "remember"
    ],
    "motivational": [
        "never give up", "dream", "success", "achieve", "win", "possible", "believe",
        "power", "strength", "overcome", "passion", "greatness", "fight", "focus",
        "work hard", "discipline", "champion"
    ],
    "controversial": [
        "wrong", "disagree", "lie", "hate", "truth is", "overrated", "nobody talks about",
        "mistake", "scam", "stop", "myth", "fake", "bad", "refuse", "terrible", "problem"
    ],
    "gameplay": [
        "game", "play", "kill", "clutch", "boss", "shot", "win", "round",
        "enemy", "level", "power", "attack", "speed", "score", "combat", "fight"
    ],
    "best_overall": [
        "best", "worst", "amazing", "incredible", "unbelievable", "important", "crucial",
        "huge", "insane", "never", "always", "game changer", "secret", "reality", "powerful"
    ],
}


def _get_attr(item: Any, key: str, default: Any = None) -> Any:
    """Helper to access dict key or object attribute."""
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _snap_to_segment_boundaries(
    start: float,
    end: float,
    segments: list[Any],
    video_duration: float
) -> tuple[float, float, str]:
    """Snap start and end timestamps to nearest segment boundaries to avoid cutting mid-thought."""
    if not segments:
        return max(0.0, start), min(video_duration if video_duration > 0 else end, end), ""

    # Find segment whose start is closest to proposed start
    closest_start_seg = min(
        segments,
        key=lambda s: abs(_get_attr(s, "start", 0.0) - start)
    )
    snapped_start = float(_get_attr(closest_start_seg, "start", start))

    # Find segment whose end is closest to proposed end
    closest_end_seg = min(
        segments,
        key=lambda s: abs(_get_attr(s, "end", end) - end)
    )
    snapped_end = float(_get_attr(closest_end_seg, "end", end))

    # Ensure valid duration
    if snapped_end <= snapped_start:
        snapped_end = snapped_start + 25.0

    if video_duration > 0:
        snapped_end = min(video_duration, snapped_end)

    # Collect transcript text between snapped boundaries
    included_texts = []
    for s in segments:
        s_start = _get_attr(s, "start", 0.0)
        s_end = _get_attr(s, "end", 0.0)
        if s_end >= snapped_start and s_start <= snapped_end:
            text = _get_attr(s, "text", "").strip()
            if text:
                included_texts.append(text)

    clip_text = " ".join(included_texts)
    return round(snapped_start, 2), round(snapped_end, 2), clip_text


def _deduplicate_moments(moments: list[DetectedMoment]) -> list[DetectedMoment]:
    """Remove overlapping moments and prioritize higher scores."""
    moments.sort(key=lambda m: m.score, reverse=True)
    selected: list[DetectedMoment] = []

    for m in moments:
        overlapping = False
        for existing in selected:
            overlap = max(0.0, min(m.end, existing.end) - max(m.start, existing.start))
            union = max(m.end, existing.end) - min(m.start, existing.start)
            iou = overlap / union if union > 0 else 0.0

            if iou > 0.35 or abs(m.start - existing.start) < 12.0:
                overlapping = True
                break

        if not overlapping:
            selected.append(m)

    return selected


async def _detect_with_llm(
    segments: list[Any],
    mode: str,
    target_duration: int,
    video_duration: float,
    progress_callback: Callable[[float], Any] | None = None
) -> list[DetectedMoment]:
    """Detect moments by splitting transcript into windows and prompting OpenAI."""
    client = AsyncOpenAI(api_key=OPENAI_API_KEY)
    mode_desc = MODE_DESCRIPTIONS.get(mode, MODE_DESCRIPTIONS["best_overall"])

    # Build overlapping windows of ~120s with 30s overlap (step 90s)
    window_duration = 120.0
    window_step = 90.0

    max_end_time = video_duration
    if max_end_time <= 0 and segments:
        max_end_time = max(_get_attr(s, "end", 0.0) for s in segments)
    if max_end_time <= 0:
        max_end_time = 120.0

    windows: list[tuple[float, float, list[Any]]] = []
    cur_start = 0.0
    while cur_start < max_end_time:
        cur_end = min(max_end_time, cur_start + window_duration)
        w_segs = [
            s for s in segments
            if _get_attr(s, "end", 0.0) >= cur_start and _get_attr(s, "start", 0.0) <= cur_end
        ]
        if w_segs:
            windows.append((cur_start, cur_end, w_segs))
        cur_start += window_step
        if cur_end >= max_end_time:
            break

    total_windows = max(1, len(windows))
    detected_candidates: list[DetectedMoment] = []

    for w_idx, (w_start, w_end, w_segs) in enumerate(windows):
        transcript_lines = []
        for s in w_segs:
            s_s = _get_attr(s, "start", 0.0)
            s_e = _get_attr(s, "end", 0.0)
            s_t = _get_attr(s, "text", "").strip()
            transcript_lines.append(f"[{s_s:.1f}s - {s_e:.1f}s]: {s_t}")

        window_text = "\n".join(transcript_lines)

        prompt = f"""You are an elite short-form video editor for TikTok, YouTube Shorts, and Instagram Reels.
Your task is to identify the most compelling, viral, standalone clip from the transcript excerpt below.

CLIP SPECIFICATIONS:
- Mode: {mode} ({mode_desc})
- Target Clip Duration: ~{target_duration} seconds (acceptable range: 15 to {min(90, target_duration + 20)} seconds).
- The clip MUST start with a strong hook and end on a completed thought or sentence (never cut mid-sentence).

HOOK & TONE ANALYSIS REQUIREMENTS:
Analyze the opening 3-5 seconds of the clip for:
1. Sarcasm & Irony: Detect witty mockery, cynical disbelief, sarcasm, or satirical banter (0.0 to 10.0).
2. Seriousness & Gravity: Detect solemn confessions, hard truths, emotional vulnerability, or crisis (0.0 to 10.0).
3. Conversational Tension: Detect debates, callouts, disagreements, and stakes (0.0 to 10.0).
4. Curiosity Gap: Detect open loops and irresistible mystery (0.0 to 10.0).
5. Hook Type: e.g. "Sarcastic Irony", "Serious Hard Truth", "Contrarian Challenge", "Curiosity Mystery Gap", "High-Tension Callout", "Humorous Banter".
6. Hook Score: (1.0 to 10.0) reflecting the stopping power of the opening words.

TRANSCRIPT EXCERPT:
{window_text}

Respond strictly in JSON format with the following structure:
{{
  "moments": [
    {{
      "start": <float start timestamp in seconds>,
      "end": <float end timestamp in seconds>,
      "title": "<Catchy, viral title under 60 chars>",
      "description": "<Punchy 1-2 sentence social media description>",
      "category": "{mode}",
      "score": <float between 1.0 and 10.0>,
      "hook_text": "<Clean opening hook line>",
      "hook_type": "<Hook archetype name>",
      "hook_score": <float between 1.0 and 10.0>,
      "sarcasm_score": <float between 0.0 and 10.0>,
      "seriousness_score": <float between 0.0 and 10.0>,
      "curiosity_score": <float between 0.0 and 10.0>,
      "tension_score": <float between 0.0 and 10.0>,
      "hook_breakdown": "<Deep breakdown analyzing opening hook words, tone ingredients, and viewer retention>",
      "reasoning": "<Summary of why this moment will perform well>",
      "transcript_text": "<Spoken transcript of the clip>"
    }}
  ]
}}
If no compelling clip exists in this window, return {{"moments": []}}.
"""

        try:
            response = await client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": "You are an expert video clipping AI that outputs pure JSON."},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.3,
            )

            raw_content = response.choices[0].message.content or "{}"
            parsed = json.loads(raw_content)
            raw_moments = parsed.get("moments", [])

            for item in raw_moments:
                p_start = float(item.get("start", 0.0))
                p_end = float(item.get("end", 0.0))
                if p_end <= p_start:
                    continue

                # Snap to segment boundaries
                snapped_start, snapped_end, clip_text = _snap_to_segment_boundaries(
                    p_start, p_end, segments, video_duration
                )

                dur = snapped_end - snapped_start
                if dur < 12.0:
                    continue

                full_clip_text = clip_text or str(item.get("transcript_text", "")).strip()
                hook_fallback = analyze_hook(full_clip_text, duration=dur)

                h_text = str(item.get("hook_text") or hook_fallback["hook_text"]).strip()
                h_type = str(item.get("hook_type") or hook_fallback["hook_type"]).strip()
                h_score = float(item.get("hook_score") or hook_fallback["hook_score"])
                s_score = float(item.get("sarcasm_score") if item.get("sarcasm_score") is not None else hook_fallback["sarcasm_score"])
                ser_score = float(item.get("seriousness_score") if item.get("seriousness_score") is not None else hook_fallback["seriousness_score"])
                cur_score = float(item.get("curiosity_score") if item.get("curiosity_score") is not None else hook_fallback["curiosity_score"])
                ten_score = float(item.get("tension_score") if item.get("tension_score") is not None else hook_fallback["tension_score"])
                h_breakdown = str(item.get("hook_breakdown") or hook_fallback["hook_breakdown"]).strip()

                score_val = max(1.0, min(10.0, float(item.get("score", 7.0))))
                detected_candidates.append(
                    DetectedMoment(
                        start=snapped_start,
                        end=snapped_end,
                        title=str(item.get("title", f"Clip @ {int(snapped_start)}s")).strip(),
                        description=str(item.get("description", "")).strip(),
                        category=str(item.get("category", mode)).strip(),
                        score=round(score_val, 1),
                        reasoning=h_breakdown or str(item.get("reasoning", "")).strip(),
                        transcript_text=full_clip_text,
                        hook_text=h_text,
                        hook_type=h_type,
                        hook_score=round(h_score, 1),
                        sarcasm_score=round(s_score, 1),
                        seriousness_score=round(ser_score, 1),
                        curiosity_score=round(cur_score, 1),
                        tension_score=round(ten_score, 1),
                        hook_breakdown=h_breakdown,
                    )
                )
        except Exception as api_err:
            logger.warning("OpenAI detection failed for window %d: %s", w_idx + 1, api_err)

        if progress_callback:
            pct = min(95.0, ((w_idx + 1) / total_windows) * 100.0)
            if inspect.iscoroutinefunction(progress_callback):
                await progress_callback(pct)
            else:
                progress_callback(pct)

    deduped = _deduplicate_moments(detected_candidates)
    return deduped[:MAX_CLIPS_PER_VIDEO]


def _detect_with_heuristic(
    segments: list[Any],
    mode: str,
    target_duration: int,
    video_duration: float
) -> list[DetectedMoment]:
    """Heuristic fallback when OpenAI API key is unavailable or fails."""
    logger.info("Using heuristic moment detection (mode: %s, target: %ds)...", mode, target_duration)
    if not segments:
        return []

    keywords = MODE_KEYWORDS.get(mode, MODE_KEYWORDS["best_overall"])

    # Score each individual segment
    scored_segments = []
    for s in segments:
        text = _get_attr(s, "text", "")
        start = float(_get_attr(s, "start", 0.0))
        end = float(_get_attr(s, "end", 0.0))
        seg_dur = max(0.1, end - start)
        words = text.split()
        word_count = len(words)
        pace = word_count / seg_dur  # words per second

        score = 5.0

        # Question hook bonus
        if "?" in text:
            score += 1.5

        # Exclamation / emotion bonus
        if "!" in text:
            score += 1.0

        # Dynamic speaking pace bonus (2.2 - 3.8 words/sec is typical engaging delivery)
        if 2.2 <= pace <= 3.8:
            score += 1.0

        # Mode keyword matching
        text_lower = text.lower()
        keyword_hits = sum(1 for kw in keywords if kw in text_lower)
        score += min(2.5, keyword_hits * 0.8)

        # Capitalized words (vocal emphasis)
        emphasis_count = sum(1 for w in words if w.isupper() and len(w) > 1)
        score += min(1.0, emphasis_count * 0.4)

        scored_segments.append({
            "segment": s,
            "start": start,
            "end": end,
            "text": text,
            "score": score,
        })

    # Slide window over segments to aggregate into candidate clips
    min_dur = max(15.0, float(target_duration - 12))
    max_dur = float(target_duration + 15)
    candidates: list[DetectedMoment] = []

    for i in range(len(scored_segments)):
        current_dur = 0.0
        window_texts = []
        window_scores = []
        start_time = scored_segments[i]["start"]
        end_time = start_time

        for j in range(i, len(scored_segments)):
            seg_info = scored_segments[j]
            current_dur = seg_info["end"] - start_time
            window_texts.append(seg_info["text"])
            window_scores.append(seg_info["score"])
            end_time = seg_info["end"]

            if current_dur >= min_dur:
                if current_dur <= max_dur or len(window_texts) == 1:
                    avg_score = sum(window_scores) / len(window_scores)

                    # Sentence closure bonus
                    last_text = seg_info["text"].strip()
                    if last_text and last_text[-1] in [".", "!", "?"]:
                        avg_score += 0.8

                    # Hook start bonus
                    first_text = scored_segments[i]["text"].strip()
                    if "?" in first_text:
                        avg_score += 0.7

                    clip_text = " ".join(t.strip() for t in window_texts if t.strip())
                    pace_val = len(clip_text.split()) / max(0.1, current_dur)
                    hook_data = analyze_hook(clip_text, duration=current_dur, speaker_pace=pace_val)

                    # Blended viral score prioritizing hook stopping power (55% hook, 45% segment body)
                    blended_score = round(min(9.9, max(4.0, (avg_score * 0.45) + (hook_data["hook_score"] * 0.55))), 1)

                    # Clean hook-derived title
                    title_candidate = hook_data["hook_text"]
                    if len(title_candidate) > 55:
                        title_candidate = title_candidate[:52] + "..."
                    title = title_candidate if title_candidate else f"Highlight at {int(start_time)}s"

                    candidates.append(
                        DetectedMoment(
                            start=round(start_time, 2),
                            end=round(end_time, 2),
                            title=title,
                            description=f"{hook_data['hook_type']} clip with high engagement potential.",
                            category=mode,
                            score=blended_score,
                            reasoning=hook_data["hook_breakdown"],
                            transcript_text=clip_text,
                            hook_text=hook_data["hook_text"],
                            hook_type=hook_data["hook_type"],
                            hook_score=hook_data["hook_score"],
                            sarcasm_score=hook_data["sarcasm_score"],
                            seriousness_score=hook_data["seriousness_score"],
                            curiosity_score=hook_data["curiosity_score"],
                            tension_score=hook_data["tension_score"],
                            hook_breakdown=hook_data["hook_breakdown"],
                        )
                    )
                if current_dur > max_dur:
                    break

    deduped = _deduplicate_moments(candidates)
    return deduped[:MAX_CLIPS_PER_VIDEO]


async def detect_moments(
    full_text: str,
    segments: list[Any],
    mode: str = "best_overall",
    target_duration: int = 40,
    video_duration: float = 0.0,
    progress_callback: Callable[[float], Any] | None = None
) -> list[DetectedMoment]:
    """Detect compelling vertical clips from transcript.

    Uses OpenAI LLM when OPENAI_API_KEY is configured, otherwise falls back to
    intelligent heuristic scoring based on speech pace, question density, and keywords.

    Args:
        full_text: Complete transcript string.
        segments: List of TranscriptSegment objects or dictionaries.
        mode: Detection mode (funny, interesting, educational, motivational, controversial, best_overall).
        target_duration: Desired clip duration in seconds.
        video_duration: Total video duration in seconds.
        progress_callback: Optional callable accepting progress percentage float (0-100).

    Returns:
        list[DetectedMoment]: Sorted list of detected moments by score descending.
    """
    logger.info(
        "Detecting moments: mode=%s, target_duration=%ds, total_segments=%d",
        mode,
        target_duration,
        len(segments),
    )

    moments: list[DetectedMoment] = []

    if OPENAI_API_KEY and OPENAI_API_KEY.strip():
        try:
            moments = await _detect_with_llm(
                segments=segments,
                mode=mode,
                target_duration=target_duration,
                video_duration=video_duration,
                progress_callback=progress_callback,
            )
        except Exception as err:
            logger.error("LLM moment detection failed, falling back to heuristics: %s", err)
            moments = []

    if not moments:
        moments = _detect_with_heuristic(
            segments=segments,
            mode=mode,
            target_duration=target_duration,
            video_duration=video_duration,
        )

    # If still no moments (e.g. video had very short or empty transcript), synthesize a clip from video start
    if not moments and video_duration > 0:
        clip_end = min(video_duration, float(target_duration))
        fallback_hook = analyze_hook(full_text[:300] if full_text else "", duration=float(target_duration))
        moments.append(
            DetectedMoment(
                start=0.0,
                end=round(clip_end, 2),
                title="Full Video Highlight",
                description="Selected highlight from the video.",
                category=mode,
                score=7.0,
                reasoning=fallback_hook["hook_breakdown"] or "Default clip generated for short or speech-less video.",
                transcript_text=full_text[:300] if full_text else "",
                hook_text=fallback_hook["hook_text"],
                hook_type=fallback_hook["hook_type"],
                hook_score=fallback_hook["hook_score"],
                sarcasm_score=fallback_hook["sarcasm_score"],
                seriousness_score=fallback_hook["seriousness_score"],
                curiosity_score=fallback_hook["curiosity_score"],
                tension_score=fallback_hook["tension_score"],
                hook_breakdown=fallback_hook["hook_breakdown"],
            )
        )

    if progress_callback:
        if inspect.iscoroutinefunction(progress_callback):
            await progress_callback(100.0)
        else:
            progress_callback(100.0)

    # Sort descending by score
    moments.sort(key=lambda m: m.score, reverse=True)
    return moments
