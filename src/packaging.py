"""Hook scoring + title/thumbnail lint for Tech Shot.

Adapted idea from Jakeschincariol/youtube-agent-skill (MIT): score the hook
before building, and lint title + thumbnail text as one pairing.  This is a
Hindi/English heuristic for Tech Shot Shorts, not a virality predictor.
"""

import re

CURIOSITY = (
    "kyu", "kaise", "galti", "sach", "hidden", "secret", "mat", "nahi",
    "why", "how", "mistake", "truth", "stop", "never", "before",
)
BENEFIT = (
    "bacha", "save", "free", "tez", "fast", "safe", "privacy", "paisa",
    "battery", "storage", "best", "sasta", "kaam", "useful",
)
VAGUE = {"best", "amazing", "ultimate", "complete", "guide", "video", "new"}


def _words(text):
    return re.findall(r"[a-z0-9%₹]+", (text or "").lower())


def score_hook(hook):
    text = (hook or "").lower()
    words = _words(hook)
    parts = {}
    parts["specificity"] = min(25, (12 if re.search(r"\d", text) else 0)
                               + (8 if any(w in text for w in ("india", "phone", "whatsapp", "android", "laptop", "tv")) else 0)
                               + (5 if len(words) >= 6 else 0))
    parts["curiosity"] = min(25, sum(9 for w in CURIOSITY if w in text))
    parts["benefit"] = min(20, sum(8 for w in BENEFIT if w in text))
    parts["address"] = 15 if any(w in text for w in ("aap", "tum", "you", "your", "sabko", "kharidne")) else 5
    if 6 <= len(words) <= 14:
        parts["brevity"] = 15
    elif len(words) <= 18:
        parts["brevity"] = 9
    else:
        parts["brevity"] = 3
    total = sum(parts.values())
    verdict = "STRONG" if total >= 70 else "WORKABLE" if total >= 50 else "WEAK"
    fixes = []
    if parts["specificity"] < 12:
        fixes.append("number/model/price jodo")
    if parts["curiosity"] < 9:
        fixes.append("galti/sach/kyu wala curiosity gap jodo")
    if parts["benefit"] < 8:
        fixes.append("viewer ko fayda saaf bolo")
    if parts["brevity"] < 9:
        fixes.append("hook chhota karo (6-14 words)")
    return {"hook": hook, "score": total, "verdict": verdict,
            "parts": parts, "fixes": fixes}


def lint_title(title, thumb=""):
    problems = []
    title_words = _words(title)
    thumb_words = set(_words(thumb))
    if len(title or "") > 70:
        problems.append("title 70 chars se lamba hai, mobile par katega")
    if len(title_words) < 4:
        problems.append("title bahut chhota/vague hai")
    if title_words and all(w in VAGUE for w in title_words[:3]):
        problems.append("title ki shuruaat vague hai, main keyword pehle lao")
    overlap = [w for w in title_words if w in thumb_words and len(w) > 3]
    if thumb and len(overlap) >= 3:
        problems.append("title aur thumbnail same baat dohra rahe hain: "
                        + ", ".join(sorted(set(overlap))[:5]))
    if thumb and len(_words(thumb)) > 5:
        problems.append("thumbnail text 5 words se zyada hai")
    return {"title": title, "thumb": thumb, "ok": not problems,
            "problems": problems}
