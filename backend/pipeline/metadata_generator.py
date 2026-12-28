"""AI Viral Title and Platform-Optimized Hashtag Generator for ClipperAI.

Generates attention-grabbing YouTube Shorts, TikTok, and Instagram Reels
titles, descriptions, and hashtags based on:
- Spoken transcript text and opening hook
- Sound events (Explosions, Police Pursuits, Gunfire, Crashes)
- Multi-signal action, entertainment, and tone scores
- Content category (gameplay, funny, controversial, podcast, etc.)
"""

import re
import random
from typing import Any


# ── Curated Tag Collections ───────────────────────────────────────────────────

GAMEPLAY_CORE_TAGS = [
    "#GTAVI", "#GTA6", "#GrandTheftAuto", "#GamingClips", "#Gaming",
    "#Gamer", "#ViralGaming", "#GamerLife", "#GameHighlights"
]

POLICE_TAGS = [
    "#PoliceChase", "#5StarWanted", "#GetawayDriver", "#PoliceEscape",
    "#WantedLevel", "#GTA6Police", "#HighSpeedPursuit"
]

ACTION_CRASH_TAGS = [
    "#CarCrash", "#Explosion", "#Wrecked", "#GTAStunts", "#Supercar",
    "#InsaneStunts", "#CarWreck", "#Chaos"
]

COMBAT_TAGS = [
    "#Gunfight", "#Clutch", "#Shooter", "#Combat", "#Firefight",
    "#Sniper", "#Headshot", "#ActionPacked"
]

PODCAST_CORE_TAGS = [
    "#Podcast", "#PodcastClips", "#Shorts", "#RealTalk", "#DeepDive",
    "#Mindset", "#Interview", "#ViralClips", "#LifeAdvice"
]

FUNNY_TAGS = [
    "#Funny", "#GamingFail", "#InstantKarma", "#Lol", "#Meme",
    "#FunnyMoments", "#Comedy", "#Hilarious"
]

PLATFORM_SPECIFIC_TAGS = {
    "youtube": ["#Shorts", "#YouTubeShorts", "#ViralShorts"],
    "tiktok": ["#FYP", "#ForYouPage", "#Trending", "#Viral"],
    "reels": ["#Reels", "#ReelsInstagram", "#InstaReels", "#ExplorePage"]
}


# ── Title Generation Engine ───────────────────────────────────────────────────

def _extract_core_subject(text: str) -> str:
    """Extract a concise 2-4 word subject from transcript text."""
    if not text:
        return "This Moment"

    clean = re.sub(r"[^\w\s]", "", text).strip()
    words = clean.split()
    if len(words) <= 4:
        return clean.title()

    # Look for key nouns and action verbs
    key_terms = []
    stopwords = {
        "i", "you", "he", "she", "it", "we", "they", "the", "a", "an", "and",
        "or", "but", "in", "on", "at", "to", "for", "with", "about", "that",
        "this", "is", "was", "are", "were", "been", "have", "had", "just",
        "like", "yeah", "know", "mean", "so", "kind", "got", "get", "when"
    }
    for w in words:
        wl = w.lower()
        if wl not in stopwords and len(wl) >= 3:
            key_terms.append(w.capitalize())
        if len(key_terms) >= 3:
            break

    if key_terms:
        return " ".join(key_terms)
    return " ".join(words[:3]).title()


def generate_clip_titles(
    transcript_text: str = "",
    hook_text: str = "",
    hook_type: str = "Engaging Hook",
    sound_events: list[str] | None = None,
    action_score: float = 0.0,
    entertainment_score: float = 0.0,
    category: str = "gameplay",
    existing_title: str = ""
) -> list[dict[str, str]]:
    """Generate 4 distinct title styles optimized for high click-through rates (CTR).

    Styles:
      1. 🔥 High Action / Hype
      2. 🤔 Curiosity / Open Loop
      3. ⚡ Short & Punchy Meme
      4. 🎬 Story / Cinematic Hook
    """
    events = sound_events or []
    has_police = any("police" in s.lower() or "siren" in s.lower() for s in events)
    has_crash = any("explosion" in s.lower() or "crash" in s.lower() for s in events)
    has_gunfire = any("gunfire" in s.lower() or "screech" in s.lower() for s in events)
    is_gameplay = category == "gameplay" or bool(events) or action_score >= 6.0

    subject = _extract_core_subject(hook_text or transcript_text)

    # 1. 🔥 High Action / Hype Titles
    if has_police and has_crash:
        hype_options = [
            "INSANE 5-Star Police Escape Ended in Fire! 🚔💥",
            "They Sent The Entire Force After Me... 🚨💨",
            "UNREAL 5-Star Getaway in GTA VI! 🏎️💨",
            "Full Speed Police Chase Ends In Catastrophe 💥🚔"
        ]
    elif has_police:
        hype_options = [
            "INSANE 5-Star Police Escape! 🚔💨",
            "Outsmarting The Entire Police Department 🚨🏎️",
            "This Getaway Driver Is Actually Built Different 💨🚔",
            "5-Star Wanted Level vs Supercar! 🏎️🚨"
        ]
    elif has_crash:
        hype_options = [
            "MASSIVE Explosion Chaos in GTA VI! 💥🔥",
            "High Speed Crash Gone Completely Wrong 🏎️💥",
            "The Most Destructive Stunt In Vice City 💥😱",
            "Physics Left The Chat At 200 MPH 🚗💨"
        ]
    elif has_gunfire:
        hype_options = [
            "Unbelievable Shootout Clutch! 🎯🔥",
            "They Really Thought They Had Me Cornered 🔫🔥",
            "Surviving Against Impossible Odds! 💥🔥",
            "Intense Combat Action You Can't Miss! ⚡🎯"
        ]
    elif is_gameplay or action_score >= 6.5:
        hype_options = [
            f"INSANE Gameplay Action: {subject}! 🏎️💥",
            "The Most Ridiculous Move Ever Pulled Off! 🤯🔥",
            "Nobody Expected This Play To Actually Work! ⚡🎮",
            f"Pure Adrenaline in Vice City: {subject} 🌴🔥"
        ]
    else:
        # Conversational / Podcast Hype
        hype_options = [
            f"The Brutal Truth About {subject}! 🎙️🔥",
            "This One Realization Changes Everything! 🤯⚡",
            f"Why Everyone Is Completely Wrong About {subject}! 💯",
            "The Most Intense Story You Will Hear Today! 🔥🎙️"
        ]

    # 2. 🤔 Curiosity / Open Loop Titles
    if is_gameplay:
        curiosity_options = [
            "Nobody Survived This GTA VI Chase... 💀",
            "Wait For The Exact Second Everything Goes Wrong... 👀",
            "The 1 Mistake That Ruined This Entire Mission... 🤯",
            "Watch What Happens When You Push This Button... ⚠️",
            "I Still Can't Believe This Actually Happened In-Game 😳"
        ]
    else:
        curiosity_options = [
            f"The Real Reason Nobody Talks About {subject}... 👀",
            "You Won't Believe What Happened Right After This... 🤯",
            f"What They Don't Tell You About {subject}... 🤫",
            "Wait Until You Hear The Ending Of This Story... 🎯",
            "This Sounds Crazy Until You Experience It Yourself... 🧠"
        ]

    # 3. ⚡ Short & Punchy Meme Titles
    if is_gameplay:
        short_options = [
            "GTA VI Physics Never Miss 🎯💀",
            "Average Day in Vice City 🌴💀",
            "Bro Did Not See That Coming 😭",
            "Mission Failed Successfully 🎯",
            "Instant Regret 🏎️💥",
            "Bro Thought He Was Safe 😭🚔"
        ]
    else:
        short_options = [
            "He Really Said That... 💀",
            f"Real Talk on {subject} 🎯",
            "No Filter On This One 🎙️",
            "Hard Truth To Swallow 💯",
            "Hits Way Too Close To Home 💔",
            "Bro Spoke Pure Facts 🗣️🔥"
        ]

    # 4. 🎬 Story / Context Hook Titles
    if is_gameplay:
        story_options = [
            "The Most Cinematic Getaway in GTA VI 🎬",
            "When The Whole City Comes After You 🌆🚨",
            f"Full Heist Breakdown: {subject} 💰",
            "Every Cop in Vice City in One Place 🚔👀"
        ]
    else:
        story_options = [
            f"How {subject} Transformed My Entire Life 📖",
            "The Conversation That Changed Everything 🎙️",
            f"The Untold Story of {subject} 🎯",
            "When Reality Finally Hits You Hard 🌧️"
        ]

    # Seed-free randomized selection
    chosen_hype = random.choice(hype_options)
    chosen_curiosity = random.choice(curiosity_options)
    chosen_short = random.choice(short_options)
    chosen_story = random.choice(story_options)

    return [
        {
            "id": "hype",
            "label": "High Action / Hype",
            "emoji": "🔥",
            "title": chosen_hype
        },
        {
            "id": "curiosity",
            "label": "Curiosity / Open Loop",
            "emoji": "🤔",
            "title": chosen_curiosity
        },
        {
            "id": "short",
            "label": "Short & Viral Meme",
            "emoji": "⚡",
            "title": chosen_short
        },
        {
            "id": "story",
            "label": "Story & Cinematic",
            "emoji": "🎬",
            "title": chosen_story
        }
    ]


# ── Hashtag Engine ────────────────────────────────────────────────────────────

def generate_clip_hashtags(
    sound_events: list[str] | None = None,
    category: str = "gameplay",
    action_score: float = 0.0,
    transcript_text: str = "",
    platform: str = "youtube"
) -> list[str]:
    """Generate platform-optimized hashtag arrays based on content signals."""
    events = sound_events or []
    has_police = any("police" in s.lower() or "siren" in s.lower() for s in events)
    has_crash = any("explosion" in s.lower() or "crash" in s.lower() for s in events)
    has_gunfire = any("gunfire" in s.lower() or "screech" in s.lower() for s in events)
    is_gameplay = category == "gameplay" or bool(events) or action_score >= 6.0

    tags: list[str] = []

    # 1. Platform-specific tags
    platform_key = platform.lower()
    if platform_key in PLATFORM_SPECIFIC_TAGS:
        tags.extend(PLATFORM_SPECIFIC_TAGS[platform_key])
    else:
        tags.extend(PLATFORM_SPECIFIC_TAGS["youtube"])

    # 2. Content specific tags
    if is_gameplay:
        tags.extend(GAMEPLAY_CORE_TAGS[:5])
        if has_police:
            tags.extend(POLICE_TAGS[:4])
        if has_crash:
            tags.extend(ACTION_CRASH_TAGS[:4])
        if has_gunfire:
            tags.extend(COMBAT_TAGS[:4])
        if action_score >= 8.0:
            tags.extend(["#InsaneMoments", "#ActionGaming"])
    else:
        tags.extend(PODCAST_CORE_TAGS[:6])
        if "funny" in category or "comedy" in category:
            tags.extend(FUNNY_TAGS[:4])
        else:
            tags.extend(["#Wisdom", "#TrendingClips", "#LifeLessons"])

    # Deduplicate while preserving order
    seen = set()
    deduped = []
    for t in tags:
        t_clean = t.strip()
        if not t_clean.startswith("#"):
            t_clean = f"#{t_clean}"
        t_lower = t_clean.lower()
        if t_lower not in seen:
            seen.add(t_lower)
            deduped.append(t_clean)

    return deduped[:12]


# ── Full Ready-to-Post Social Kit ─────────────────────────────────────────────

def generate_clip_metadata(
    clip_data: dict[str, Any],
    platform: str = "youtube"
) -> dict[str, Any]:
    """Generate complete social upload kit for a clip."""
    transcript = clip_data.get("transcript_text") or ""
    hook_text = clip_data.get("hook_text") or ""
    hook_type = clip_data.get("hook_type") or "Engaging Hook"
    sound_events = clip_data.get("sound_events") or []
    action_score = float(clip_data.get("action_score") or 0.0)
    entertainment_score = float(clip_data.get("entertainment_score") or 0.0)
    category = clip_data.get("category") or "gameplay"
    existing_title = clip_data.get("title") or ""

    title_options = generate_clip_titles(
        transcript_text=transcript,
        hook_text=hook_text,
        hook_type=hook_type,
        sound_events=sound_events,
        action_score=action_score,
        entertainment_score=entertainment_score,
        category=category,
        existing_title=existing_title
    )

    primary_title = title_options[0]["title"]
    all_hashtags = generate_clip_hashtags(
        sound_events=sound_events,
        category=category,
        action_score=action_score,
        transcript_text=transcript,
        platform=platform
    )

    tags_line = " ".join(all_hashtags)

    # Teaser & Description formatting
    clean_teaser = hook_text.strip().strip('"') if hook_text else ""
    if not clean_teaser and transcript:
        clean_teaser = transcript[:140].strip() + "..."
    if not clean_teaser:
        clean_teaser = "High octane highlights from GTA VI gameplay."

    # YouTube Shorts Package (ready for Ctrl+V directly into YouTube Studio)
    yt_package = (
        f"{primary_title}\n\n"
        f"{clean_teaser}\n\n"
        f"💬 Rate this moment 1-10 in the comments below! 👇\n\n"
        f"{tags_line}"
    )

    # TikTok Package (punchy caption with inline hashtags)
    tt_package = f"{primary_title} {clean_teaser[:90]} {tags_line}"

    # Instagram Reels Package (clean spacing + call to action)
    reels_package = (
        f"{primary_title} 🎬\n\n"
        f"\"{clean_teaser}\"\n\n"
        f"Share this with someone who needs to see it! ↗️\n"
        f"Follow for more viral clips daily! 🔥\n\n"
        f".\n.\n"
        f"{tags_line}"
    )

    packages = {
        "youtube": {
            "title": primary_title,
            "text": yt_package,
            "hashtags": all_hashtags
        },
        "tiktok": {
            "title": primary_title,
            "text": tt_package,
            "hashtags": all_hashtags
        },
        "reels": {
            "title": primary_title,
            "text": reels_package,
            "hashtags": all_hashtags
        }
    }

    selected_pkg = packages.get(platform, packages["youtube"])

    return {
        "primary_title": primary_title,
        "title_options": title_options,
        "hashtags": all_hashtags,
        "description": f"{clean_teaser}\n\n{tags_line}",
        "package": selected_pkg,
        "packages": packages
    }
