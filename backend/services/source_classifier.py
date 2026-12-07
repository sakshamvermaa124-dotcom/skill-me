"""Turn raw acquisition data into a clean source name and a channel.

attribution.js stores what the browser saw: utm_source, the referrer URL and a first-touch source
name it derived from the referrer. Those raw values split one source into many keys
("linkedin" vs "com.linkedin.android") and misfile some visits: the Gmail Android app sends
`android-app://com.google.android.gm/`, which the browser script reads as "google".

This module re-reads the raw values on the server, so every applicant (old and new) gets:
    source  : a display name, e.g. "Google", "LinkedIn", "Gmail", "ChatGPT", or the bare hostname
    channel : one of CHANNELS, e.g. "Search", "AI assistants", "Social", "Email"

The same `classify()` also labels DataFast referrer rows ("Google", "linkedin.com", "Direct / None"),
so website visitors and applicants line up under the same names.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

DIRECT = "Direct"
BEFORE_TRACKING = "Before tracking"

# Display order in the admin tab.
CHANNELS = [
    "Search", "AI assistants", "Social", "Email", "Job & career sites", "Paid ads",
    "Other websites", DIRECT, BEFORE_TRACKING,
]

CHANNEL_HELP = {
    "Search": "Found SkillMe on a search engine (Google, Bing, Brave, Yahoo...).",
    "AI assistants": "Followed a link from an AI chat (ChatGPT, Gemini, Perplexity...).",
    "Social": "Came from a social app or post (LinkedIn, Instagram, WhatsApp, X...).",
    "Email": "Clicked a link in an email (Gmail, Outlook, or a utm_medium=email link).",
    "Job & career sites": "Came from a job or internship listing site (Unstop, Internshala, Indeed...).",
    "Paid ads": "Clicked an ad (utm_medium cpc / paid / ads).",
    "Other websites": "Clicked a link on some other website.",
    DIRECT: "No referrer: typed the URL, used a bookmark, or the app hid where they came from (common on WhatsApp and in-app browsers).",
    BEFORE_TRACKING: "Applied before source tracking started on 7 Nov 2026. Their source can't be recovered.",
}

# (pattern, display name, channel). Checked in order against the normalised host or name, so the
# specific rules (Gmail, Gemini) come before the general ones (Google).
_RULES: list[tuple[str, str, str]] = [
    # AI assistants
    (r"chatgpt|(^|\.)openai\.com$", "ChatGPT", "AI assistants"),
    (r"gemini\.google|bard\.google|^gemini$", "Gemini", "AI assistants"),
    (r"perplexity", "Perplexity", "AI assistants"),
    (r"(^|\.)claude\.ai$|^claude$", "Claude", "AI assistants"),
    (r"copilot\.microsoft|^copilot$", "Copilot", "AI assistants"),
    (r"(^|\.)meta\.ai$", "Meta AI", "AI assistants"),
    (r"deepseek", "DeepSeek", "AI assistants"),
    (r"(^|\.)grok\.com$|^grok$", "Grok", "AI assistants"),
    # Email apps (before Google / Yahoo search)
    (r"com\.google\.android\.gm$|mail\.google\.|^gmail", "Gmail", "Email"),
    (r"outlook\.|com\.microsoft\.office\.outlook|hotmail|live\.com$", "Outlook", "Email"),
    (r"mail\.yahoo\.", "Yahoo Mail", "Email"),
    # Search engines
    (r"googlequicksearchbox|(^|\.)google(\.|$)", "Google", "Search"),
    (r"(^|\.)bing(\.|$)", "Bing", "Search"),
    (r"duckduckgo", "DuckDuckGo", "Search"),
    (r"search\.brave|^brave$", "Brave Search", "Search"),
    (r"(^|\.)yahoo(\.|$)", "Yahoo", "Search"),
    (r"yandex", "Yandex", "Search"),
    (r"ecosia", "Ecosia", "Search"),
    (r"baidu", "Baidu", "Search"),
    # Social
    (r"linkedin|(^|\.)lnkd\.in$", "LinkedIn", "Social"),
    (r"instagram", "Instagram", "Social"),
    (r"facebook|(^|\.)fb\.(me|com)$|com\.facebook", "Facebook", "Social"),
    (r"threads\.(net|com)|^threads$", "Threads", "Social"),
    (r"(^|\.)t\.co$|twitter|(^|\.)x\.com$|^x$", "X (Twitter)", "Social"),
    (r"whatsapp|(^|\.)wa\.me$", "WhatsApp", "Social"),
    (r"(^|\.)t\.me$|telegram", "Telegram", "Social"),
    (r"youtube|youtu\.be", "YouTube", "Social"),
    (r"reddit", "Reddit", "Social"),
    (r"discord", "Discord", "Social"),
    (r"quora", "Quora", "Social"),
    (r"snapchat", "Snapchat", "Social"),
    # Job and career sites
    (r"unstop", "Unstop", "Job & career sites"),
    (r"internshala", "Internshala", "Job & career sites"),
    (r"indeed", "Indeed", "Job & career sites"),
    (r"naukri", "Naukri", "Job & career sites"),
    (r"glassdoor", "Glassdoor", "Job & career sites"),
    (r"wellfound|angel\.co", "Wellfound", "Job & career sites"),
    (r"placementkit", "PlacementKit", "Job & career sites"),
    (r"foundit|monster", "Foundit", "Job & career sites"),
]
_COMPILED = [(re.compile(p), name, ch) for p, name, ch in _RULES]

_DIRECT_TOKENS = {"", "direct", "direct / none", "direct/none", "(direct)", "none", "(none)", "null"}
_EMAIL_MEDIUMS = {"email", "e-mail", "newsletter", "mail"}
_PAID_MEDIUMS = {"cpc", "ppc", "paid", "paid_social", "paidsocial", "ads", "ad", "display", "paid_search"}


def normalise(token: str | None) -> str:
    """Lowercase host or name: 'https://www.Google.com/x' -> 'google.com',
    'android-app://com.linkedin.android/' -> 'com.linkedin.android', 'Google' -> 'google'."""
    t = (token or "").strip().lower()
    if "://" in t:
        try:
            t = urlsplit(t).hostname or ""
        except ValueError:
            t = t.split("://", 1)[1]
    t = t.split("/", 1)[0].split("?", 1)[0]
    return t[4:] if t.startswith("www.") else t


def classify(token: str | None, medium: str | None = None) -> tuple[str, str]:
    """(source display name, channel) for a host, URL, utm_source or DataFast referrer label."""
    t = normalise(token)
    # Check the raw label too: normalise() cuts "Direct / None" at the slash.
    if t in _DIRECT_TOKENS or (token or "").strip().lower() in _DIRECT_TOKENS:
        return DIRECT, DIRECT
    name, channel = t, "Other websites"
    for rx, n, ch in _COMPILED:
        if rx.search(t):
            name, channel = n, ch
            break
    m = (medium or "").strip().lower()
    if m in _EMAIL_MEDIUMS:
        channel = "Email"
    elif m in _PAID_MEDIUMS:
        channel = "Paid ads"
    return name, channel


def classify_student(s: dict) -> tuple[str, str]:
    """First-touch (source, channel) for one applicant row.

    The browser derived first_touch_source from either a utm_source or the referrer. When it came
    from the referrer, the stored referrer URL is more precise (it tells the Gmail app apart from
    Google search), so it wins. utm_medium only counts when it belongs to that same utm_source.
    """
    if not s.get("attribution_captured"):
        return BEFORE_TRACKING, BEFORE_TRACKING
    first = (s.get("first_touch_source") or "").strip()
    utm = (s.get("utm_source") or "").strip()
    ref = (s.get("referrer") or "").strip()
    from_utm = bool(utm) and utm.lower() == first.lower()
    if from_utm:
        return classify(first, s.get("utm_medium"))
    if ref:
        return classify(ref)
    return classify(first or utm or "direct")


def landing_path(url: str | None) -> str:
    """'/internships/python?utm_source=x' -> '/internships/python'. Empty -> '(unknown)'."""
    p = (url or "").strip()
    if not p:
        return "(unknown)"
    p = p.split("?", 1)[0].split("#", 1)[0]
    if len(p) > 1:
        p = p.rstrip("/")
    return p.removesuffix(".html") or "/"


def referrer_label(url: str | None) -> str | None:
    """A readable referring page: host plus path, without the query string or trailing slash."""
    u = (url or "").strip()
    if not u:
        return None
    try:
        parts = urlsplit(u)
    except ValueError:
        return u[:120]
    host = (parts.hostname or "").removeprefix("www.")
    path = parts.path.rstrip("/") if parts.path not in ("", "/") else ""
    if parts.scheme == "android-app":
        return f"{host} (Android app)"
    return (host + path)[:120] or u[:120]
