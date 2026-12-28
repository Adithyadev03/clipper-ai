"""Comprehensive Hook & Tone Analysis Engine for ClipperAI.

Analyzes the opening hook of video transcripts for:
- Sarcasm & Irony
- Seriousness, Gravity & Vulnerability
- Contrarian / Pattern Interrupt strength
- Curiosity Gap & Open Loops
- Conversational Tension & Stakes
- Humor & Banter
"""

import re
from typing import Any


# ── Lexicons and Patterns ──────────────────────────────────────────────────

# Sarcasm, irony, and satirical cues
SARCASM_EXPLICIT_KEYWORDS = [
    "obviously", "clearly", "yeah right", "of course", "oh sure", "brilliant",
    "genius", "what a surprise", "total shocker", "shocker", "surprise surprise",
    "totally makes sense", "as if", "what could go wrong", "real smart",
    "great idea", "love that", "because clearly", "no shit", "big surprise",
    "groundbreaking", "so enlightened", "masterclass", "let me guess",
    "bougie", "clown", "pretend", "fancy", "guru", "quote unquote", "supposedly"
]

SARCASM_PHRASE_PATTERNS = [
    re.compile(r"\b(yeah\s*,?\s*right|oh\s+sure|great\s+idea|what\s+a\s+(genius|surprise|shocker))\b", re.IGNORECASE),
    re.compile(r"\b(because\s+obviously|totally\s+normal|what\s+could\s+(possibly\s+)?go\s+wrong)\b", re.IGNORECASE),
    re.compile(r"\b(no\s+way\s*,?\s*really|love\s+that\s+for\s+(them|us|you)|masterclass\s+in)\b", re.IGNORECASE),
    re.compile(r"\b(as\s+if\s+that\s+works?|let\s+me\s+guess|color\s+me\s+surprised)\b", re.IGNORECASE),
]

# Seriousness, gravity, and vulnerable moments
SERIOUSNESS_KEYWORDS = [
    "hard truth", "brutal reality", "reality is", "honestly", "brutally honest",
    "failed", "failure", "mistake", "regret", "lost everything", "crisis",
    "pain", "struggle", "trauma", "depressed", "depression", "anxiety",
    "scared", "fear", "death", "die", "fatal", "ruined", "destroyed",
    "sacrifice", "consequences", "urgent", "critical", "wake up call",
    "serious problem", "devastating", "rock bottom", "no joke", "heartbreaking",
    "dark time", "broke down", "honest truth", "harsh reality", "suffered",
    "never told anyone", "ashamed", "vulnerable", "hardest thing", "terrified"
]

# Contrarian and pattern interrupt hooks
CONTRARIAN_KEYWORDS = [
    "stop doing", "don't do", "biggest lie", "wrong", "myth", "fake", "scam",
    "everyone thinks", "nobody realizes", "unpopular opinion", "complete bullshit",
    "bullshit", "overrated", "worst mistake", "toxic", "terrible advice",
    "i disagree", "called out", "call out", "refuse to", "don't believe",
    "nobody talks about", "truth nobody tells you", "dead wrong", "huge lie"
]

# Curiosity gap and mystery open loops
CURIOSITY_KEYWORDS = [
    "secret", "never guess", "turns out", "what happened", "here's why",
    "reason why", "hidden", "nobody knows", "insane story", "wait until",
    "weirdest part", "how i", "one thing that changed", "discover",
    "mind-blowing", "mystery", "the dirty secret", "what they don't want you to know",
    "i couldn't believe", "the real reason", "you won't believe"
]

# Conversational tension and conflict
TENSION_KEYWORDS = [
    "called out", "called the team out", "confronted", "fight", "screaming",
    "fired", "sued", "argument", "clash", "threatened", "betrayal",
    "all or nothing", "risk", "danger", "exploded", "tension", "pressure",
    "panicked", "chaos", "worst nightmare", "disaster", "hostile", "cut off"
]

# Humor, punchline, and banter
HUMOR_KEYWORDS = [
    "haha", "laugh", "hilarious", "joke", "funny", "absurd", "ironic",
    "silly", "lol", "smiling", "comedy", "embarrassing", "dumbest", "nuts",
    "ridiculous", "crazy", "punchline", "prank", "goofy"
]

# Conversational filler prefixes to strip for cleaner hook openings
FILLER_PREFIXES = [
    re.compile(r"^(like\s+i\s+mean|you\s+know\s+what\s+i\s+mean|you\s+know\s*,?|like\s*,?|i\s+mean\s*,?|basically\s*,?|so\s+anyway\s*,?|um\s*,?|uh\s*,?|well\s*,?)\s*", re.IGNORECASE),
    re.compile(r"^(and\s+so\s*,?|right\s*,?\s*so|yeah\s+so\s*,?|honestly\s*,?\s*like)\s*", re.IGNORECASE)
]


def clean_hook_text(text: str) -> str:
    """Extract a clean, punchy opening hook sentence, stripping rambling conversational filler."""
    if not text:
        return ""

    # Split into first sentence or first 120 chars
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    first_sentence = sentences[0] if sentences else text.strip()

    cleaned = first_sentence
    for pattern in FILLER_PREFIXES:
        cleaned = pattern.sub("", cleaned).strip()

    # Capitalize first letter
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]

    # Truncate if overly verbose
    if len(cleaned) > 130:
        cleaned = cleaned[:127] + "..."

    return cleaned or first_sentence[:120]


def analyze_hook(
    text: str,
    duration: float = 30.0,
    speaker_pace: float = 2.8
) -> dict[str, Any]:
    """Perform a deep multi-ingredient hook & tone analysis on clip speech.

    Evaluates:
      - sarcasm_score (0.0 - 10.0)
      - seriousness_score (0.0 - 10.0)
      - contrarian_score (0.0 - 10.0)
      - curiosity_score (0.0 - 10.0)
      - tension_score (0.0 - 10.0)
      - humor_score (0.0 - 10.0)
      - hook_type (e.g. 'Sarcastic Wit', 'Serious Truth', 'Contrarian Challenge', etc.)
      - hook_score (0.0 - 10.0)
      - hook_text (clean opening hook line)
      - hook_breakdown (detailed explanation of ingredients and viral appeal)
    """
    if not text:
        return {
            "hook_text": "",
            "hook_type": "Standard Conversational",
            "hook_score": 5.0,
            "sarcasm_score": 1.0,
            "seriousness_score": 5.0,
            "curiosity_score": 4.0,
            "tension_score": 3.0,
            "hook_breakdown": "Standard conversational dialogue without prominent hook polarity.",
        }

    text_lower = text.lower()
    cleaned_hook = clean_hook_text(text)

    # Focus especially on the opening 150 characters (the initial 3-5 seconds of audio)
    opening_slice = text_lower[:180]

    # 1. Sarcasm Analysis
    sarcasm_hits = sum(1 for kw in SARCASM_EXPLICIT_KEYWORDS if kw in text_lower)
    sarcasm_opening_hits = sum(1 for kw in SARCASM_EXPLICIT_KEYWORDS if kw in opening_slice)
    sarcasm_pattern_matches = sum(1 for p in SARCASM_PHRASE_PATTERNS if p.search(text))

    sarcasm_raw = (sarcasm_hits * 1.6) + (sarcasm_opening_hits * 2.2) + (sarcasm_pattern_matches * 3.0)
    # Air-quote / ironic framing check: quotes or 'like' in opening
    if re.search(r'["\']|“|”', text):
        sarcasm_raw += 1.2
    if "right" in opening_slice and ("?" in opening_slice or "," in opening_slice):
        sarcasm_raw += 1.0

    sarcasm_score = round(min(9.8, max(0.5, sarcasm_raw)), 1)

    # 2. Seriousness / Gravity Analysis
    seriousness_hits = sum(1 for kw in SERIOUSNESS_KEYWORDS if kw in text_lower)
    seriousness_opening_hits = sum(1 for kw in SERIOUSNESS_KEYWORDS if kw in opening_slice)
    seriousness_raw = (seriousness_hits * 1.8) + (seriousness_opening_hits * 2.5)

    # Question mark penalty for pure seriousness (questions usually denote curiosity or sarcasm)
    if text.count("?") >= 2 and sarcasm_score > 4.0:
        seriousness_raw -= 1.0

    seriousness_score = round(min(9.8, max(0.5, seriousness_raw if seriousness_raw > 0 else 4.0)), 1)

    # 3. Contrarian / Pattern Interrupt Analysis
    contrarian_hits = sum(1 for kw in CONTRARIAN_KEYWORDS if kw in text_lower)
    contrarian_opening_hits = sum(1 for kw in CONTRARIAN_KEYWORDS if kw in opening_slice)
    contrarian_raw = (contrarian_hits * 2.0) + (contrarian_opening_hits * 2.8)
    contrarian_score = round(min(9.8, max(0.5, contrarian_raw)), 1)

    # 4. Curiosity Gap Analysis
    curiosity_hits = sum(1 for kw in CURIOSITY_KEYWORDS if kw in text_lower)
    curiosity_opening_hits = sum(1 for kw in CURIOSITY_KEYWORDS if kw in opening_slice)
    curiosity_raw = (curiosity_hits * 1.8) + (curiosity_opening_hits * 2.4)
    if "?" in opening_slice:
        curiosity_raw += 2.2
    curiosity_score = round(min(9.8, max(0.8, curiosity_raw)), 1)

    # 5. Conversational Tension & Conflict Analysis
    tension_hits = sum(1 for kw in TENSION_KEYWORDS if kw in text_lower)
    tension_opening_hits = sum(1 for kw in TENSION_KEYWORDS if kw in opening_slice)
    tension_raw = (tension_hits * 2.2) + (tension_opening_hits * 3.0)
    if "!" in text:
        tension_raw += 1.2
    tension_score = round(min(9.8, max(0.5, tension_raw)), 1)

    # 6. Humor & Banter Analysis
    humor_hits = sum(1 for kw in HUMOR_KEYWORDS if kw in text_lower)
    humor_raw = humor_hits * 2.0
    humor_score = round(min(9.8, max(0.5, humor_raw)), 1)

    # ── Determine Primary Hook Archetype ───────────────────────────────────
    scores_map = {
        "sarcasm": sarcasm_score,
        "seriousness": seriousness_score,
        "contrarian": contrarian_score,
        "curiosity": curiosity_score,
        "tension": tension_score,
        "humor": humor_score,
    }

    # Sort dominant ingredients
    sorted_ingredients = sorted(scores_map.items(), key=lambda kv: kv[1], reverse=True)
    top_ingredient, top_val = sorted_ingredients[0]
    second_ingredient, second_val = sorted_ingredients[1]

    hook_type = "Engaging Hook"
    if top_ingredient == "sarcasm" and top_val >= 4.5:
        if second_ingredient == "tension" and second_val >= 4.0:
            hook_type = "Biting Sarcasm & Friction"
        elif second_ingredient == "humor":
            hook_type = "Satirical Banter"
        else:
            hook_type = "Sarcastic Irony"
    elif top_ingredient == "tension" and top_val >= 4.5:
        hook_type = "High-Tension Callout"
    elif top_ingredient == "contrarian" and top_val >= 4.5:
        hook_type = "Contrarian Challenge"
    elif top_ingredient == "seriousness" and top_val >= 5.5:
        if second_ingredient == "tension":
            hook_type = "Serious Crisis Reality"
        else:
            hook_type = "Serious Hard Truth"
    elif top_ingredient == "curiosity" and top_val >= 4.5:
        hook_type = "Curiosity Mystery Gap"
    elif top_ingredient == "humor" and top_val >= 4.5:
        hook_type = "Humorous Banter"
    else:
        # Balanced blend
        if seriousness_score >= sarcasm_score and seriousness_score >= 5.0:
            hook_type = "Serious Insight"
        elif sarcasm_score >= 4.0:
            hook_type = "Playful Irony"
        elif curiosity_score >= 4.0:
            hook_type = "Curiosity Hook"
        else:
            hook_type = "Fast-Paced Hook"

    # ── Calculate Overall Hook Strength Score (1.0 - 10.0) ─────────────────
    # A killer hook has high emotional polarity (high sarcasm, seriousness, tension, or curiosity)
    max_polarity = max(sarcasm_score, seriousness_score, contrarian_score, curiosity_score, tension_score)
    word_count_hook = len(cleaned_hook.split())

    # Optimal hook sentence is between 6 and 22 words
    length_bonus = 1.0 if (6 <= word_count_hook <= 22) else 0.2

    # Direct address bonus ("you", "we", "they")
    address_bonus = 0.8 if re.search(r"\b(you|your|we|they|people)\b", opening_slice) else 0.0

    # Conversational punchiness
    pace_bonus = 0.6 if (2.2 <= speaker_pace <= 3.8) else 0.0

    base_hook_score = 4.0 + (max_polarity * 0.45) + length_bonus + address_bonus + pace_bonus
    hook_score = round(min(9.9, max(3.5, base_hook_score)), 1)

    # ── Generate Structured Hook Breakdown ─────────────────────────────────
    breakdown_parts = []

    # Lead with the opening quote and hook classification
    breakdown_parts.append(
        f"**Hook Angle ({hook_type}):** Opens with \"{cleaned_hook}\""
    )

    # Breakdown ingredients: Sarcasm vs Seriousness vs Tension
    ingredient_tones = []
    if sarcasm_score >= 5.5:
        ingredient_tones.append(f"heavy sarcasm & irony ({sarcasm_score}/10)")
    elif sarcasm_score >= 3.5:
        ingredient_tones.append(f"subtle tongue-in-cheek irony ({sarcasm_score}/10)")

    if seriousness_score >= 6.0:
        ingredient_tones.append(f"high seriousness & sober reality ({seriousness_score}/10)")
    elif seriousness_score >= 4.5:
        ingredient_tones.append(f"grounded serious tone ({seriousness_score}/10)")

    if tension_score >= 5.0:
        ingredient_tones.append(f"sharp conversational tension ({tension_score}/10)")

    if contrarian_score >= 5.0:
        ingredient_tones.append(f"contrarian pattern interrupt ({contrarian_score}/10)")

    if curiosity_score >= 5.0:
        ingredient_tones.append(f"compelling curiosity gap ({curiosity_score}/10)")

    if ingredient_tones:
        tones_str = ", ".join(ingredient_tones)
        breakdown_parts.append(f"**Tone Profile:** Features {tones_str}.")

    # Viewer psychology / why it stops scrolling
    if top_ingredient == "sarcasm":
        breakdown_parts.append(
            "**Viral Retention:** The sarcastic delivery breaks viewer autopilot through witty skepticism, immediately establishing high conversational energy."
        )
    elif top_ingredient == "seriousness":
        breakdown_parts.append(
            "**Viral Retention:** High gravity and raw vulnerability stop the feed scroll by signaling genuine, high-stakes life experience or crucial warnings."
        )
    elif top_ingredient == "contrarian":
        breakdown_parts.append(
            "**Viral Retention:** Challenging common consensus provokes immediate curiosity and debate in the comments, dramatically increasing algorithmic distribution."
        )
    elif top_ingredient == "tension":
        breakdown_parts.append(
            "**Viral Retention:** Conversational friction and conflict trigger intense dopamine anticipation, compelling viewers to watch through to the resolution."
        )
    elif top_ingredient == "curiosity":
        breakdown_parts.append(
            "**Viral Retention:** Creates a powerful psychological open loop within the first 3 seconds that viewers cannot leave unanswered."
        )
    else:
        breakdown_parts.append(
            "**Viral Retention:** Engaging rhythm and relatable conversational delivery keep attention locked into the central premise."
        )

    hook_breakdown = "\n\n".join(breakdown_parts)

    return {
        "hook_text": cleaned_hook,
        "hook_type": hook_type,
        "hook_score": hook_score,
        "sarcasm_score": sarcasm_score,
        "seriousness_score": seriousness_score,
        "curiosity_score": curiosity_score,
        "tension_score": tension_score,
        "contrarian_score": contrarian_score,
        "humor_score": humor_score,
        "hook_breakdown": hook_breakdown,
    }
