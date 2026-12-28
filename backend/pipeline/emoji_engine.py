"""Semantic Keyword-to-Emoji Engine for AI Subtitles.

Analyzes spoken words and transcript segments to automatically associate
high-impact viral emojis with key concepts (vehicles, police chases, weapons,
money, hype, humor, danger, and reactions) in the style of Submagic and Opus Clip.
"""

import re
from typing import Any

# High-impact semantic categories mapped to viral emojis
EMOJI_CATEGORIES: list[tuple[re.Pattern, str, str]] = [
    # (Regex pattern, Primary Emoji, Concept Name)
    (re.compile(r"\b(cops?|police|feds?|sirens?|chase|wanted|arrest|busted|swat|sheriff|patrol)\b", re.IGNORECASE), "🚔", "police"),
    (re.compile(r"\b(cars?|drive|driving|whip|ride|lambo|ferrari|truck|speed|drifting|motor|vehicle|wheels|porsche)\b", re.IGNORECASE), "🏎️", "vehicle"),
    (re.compile(r"\b(explod(?:e|ed|ing|ion)|crash(?:ed|ing)?|blast|boom|smash(?:ed)?|wreck(?:ed)?|collision|blew\s+up|kaboom)\b", re.IGNORECASE), "💥", "explosion"),
    (re.compile(r"\b(guns?|shoot(?:ing|er|s)?|shot|bullets?|glock|rifle|sniper|weapons?|trigger|aim|headshot|ammo)\b", re.IGNORECASE), "🔫", "weapon"),
    (re.compile(r"\b(fire|lit|heat|hot|savage|flames?|burning|beast|insane|wild)\b", re.IGNORECASE), "🔥", "fire"),
    (re.compile(r"\b(money|cash|heist|rich|dollars?|bucks|bank|bag|jackpot|paid?|millionaire|profit|gold|crypto)\b", re.IGNORECASE), "💰", "money"),
    (re.compile(r"\b(dead|die(?:d|ing)?|kill(?:ed|er|ing)?|murder|skull|rip|lethal|grave|wasted)\b", re.IGNORECASE), "💀", "death"),
    (re.compile(r"\b(crazy|unreal|impossible|wtf|no\s+way|omg|unbelievable|mindblown|what|shocking)\b", re.IGNORECASE), "🤯", "shock"),
    (re.compile(r"\b(lol|lmao|haha|funny|joke|laugh(?:ing)?|troll|goofy|clown|hilarious)\b", re.IGNORECASE), "😂", "humor"),
    (re.compile(r"\b(bro|listen|told|said|speak(?:ing)?|truth|facts?|preach(?:ing)?|real\s+talk)\b", re.IGNORECASE), "🗣️", "speech"),
    (re.compile(r"\b(runs?|running|sprint(?:ing)?|escape(?:d)?|got\s+away|hurry|fast|dash|speeding|flee)\b", re.IGNORECASE), "🏃💨", "escape"),
    (re.compile(r"\b(choppers?|helicopters?|heli|airplanes?|planes?|sky|parachute|fly(?:ing)?|jet)\b", re.IGNORECASE), "🚁", "aircraft"),
    (re.compile(r"\b(clutch|wins?|winner|victory|goat|kings?|boss|champion|legends?|flawless)\b", re.IGNORECASE), "👑", "victory"),
    (re.compile(r"\b(warn(?:ing)?|danger(?:ous)?|alert|watch\s+out|look\s+out|careful|threat)\b", re.IGNORECASE), "🚨", "warning"),
    (re.compile(r"\b(sad|hurt|pain|cry(?:ing)?|tears|heartbroken|depressed|lost)\b", re.IGNORECASE), "💔", "sadness"),
    (re.compile(r"\b(miami|vice|vice\s+city|beach|ocean|sun|palms?|paradise|vacation)\b", re.IGNORECASE), "🌴", "vice_city"),
    (re.compile(r"\b(targets?|focus(?:ed)?|locked\s+in|bullseye|precision|perfect|accuracy)\b", re.IGNORECASE), "🎯", "target"),
    (re.compile(r"\b(shocks?|lightning|electric|zap|power|energy|thunder)\b", re.IGNORECASE), "⚡", "energy"),
    (re.compile(r"\b(eyes?|look|watch|see|spotted|witness|spying)\b", re.IGNORECASE), "👀", "look"),
    (re.compile(r"\b(stop|halt|freeze|wait|hold\s+on|stay|pause)\b", re.IGNORECASE), "🛑", "stop"),
]


def detect_emoji_for_text(text: str) -> tuple[str | None, str | None]:
    """Find the best matching emoji and concept for a word or phrase."""
    clean = text.strip()
    if not clean:
        return None, None

    for pattern, emoji, concept in EMOJI_CATEGORIES:
        if pattern.search(clean):
            return emoji, concept

    return None, None


def annotate_words_with_emojis(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate word timestamp dictionaries with matching emojis.

    Prevents emoji spam by enforcing a minimum interval of 1.2s between
    successive emoji triggers.
    """
    annotated = []
    last_emoji_time = -999.0

    for w in words:
        item = dict(w)
        word_text = item.get("word", "")
        start_t = float(item.get("start", 0.0))

        emoji, concept = detect_emoji_for_text(word_text)
        if emoji and (start_t - last_emoji_time >= 1.2):
            item["emoji"] = emoji
            item["concept"] = concept
            last_emoji_time = start_t
        else:
            item["emoji"] = None
            item["concept"] = None

        annotated.append(item)

    return annotated


def format_ass_word_with_emoji(
    word_text: str,
    emoji: str | None,
    is_highlighted: bool = False,
    highlight_color: str = "&H00FFFF&",
    base_color: str = "&HFFFFFF&",
    font_name: str = "Arial",
) -> str:
    """Format a word with an inline animated emoji pop in ASS subtitle syntax."""
    if not emoji:
        if is_highlighted:
            return f"{{\\c{highlight_color}}}{word_text}{{\\c{base_color}}}"
        return word_text

    # When an emoji is present, apply animated scale pop on the emoji
    # \t(0, 160, \fscx140\fscy140)\t(160, 320, \fscx100\fscy100)
    emoji_part = (
        f"{{\\fnSegoe UI Emoji\\c{highlight_color}"
        r"\t(0,160,\fscx140\fscy140)\t(160,320,\fscx100\fscy100)}"
        f"{emoji}{{\\fn{font_name}\\c{base_color}}}"
    )

    if is_highlighted:
        return f"{{\\c{highlight_color}}}{word_text} {emoji_part}{{\\c{base_color}}}"
    return f"{word_text} {emoji_part}"
