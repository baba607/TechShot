"""Tech Shot variety research queue.

Purpose: stop near-identical reels.  The queue mixes fresh signals
(Google News/Gadgets360/official blogs/Hacker News through src.news) with a
broad evergreen seed bank, then penalises topics that look like the last
14 days of reels and categories that have been over-used recently.

This is research only.  Nothing here publishes or approves a reel, and every
picked topic still needs two-source verification before scripting.
"""

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src import library, news

CATEGORIES = {
    "ai-tools": ("ai", "chatgpt", "gemini", "claude", "openai", "agent", "model"),
    "mobile-apps": ("app", "apps", "android", "whatsapp", "instagram", "youtube"),
    "phones": ("phone", "smartphone", "iphone", "pixel", "samsung", "5g"),
    "pc-hardware": ("laptop", "pc", "processor", "cpu", "motherboard", "windows", "gpu"),
    "gadgets": ("smartwatch", "watch", "earbuds", "tablet", "tv", "gadget", "camera"),
    "cyber-safety": ("scam", "fraud", "security", "cyber", "password", "privacy", "hack"),
    "tips": ("trick", "tricks", "hidden", "settings", "slow", "storage", "battery", "wi-fi", "wifi"),
    "comparison": ("best", "cheapest", "sabse", "under", "vs", "comparison"),
    "upcoming": ("upcoming", "launch", "launched", "rollout", "new feature", "update"),
}

# Broad seed bank: deliberately wider than phones/laptops so the queue can
# rotate into apps, safety, gadgets, PC, AI tools and everyday tech problems.
SEED_IDEAS = [
    ("Phone ke hidden sensors kaise check karein", "tips"),
    ("WhatsApp ke 3 privacy settings jo sabko on karne chahiye", "cyber-safety"),
    ("Free AI tools jo student ka time bachayein", "ai-tools"),
    ("Smart TV kharidne se pehle 3 galtiyan", "gadgets"),
    ("Earbuds me ANC sach me kaam karta hai ya marketing hai", "gadgets"),
    ("UPI scam se bachne ke 3 naye tareeke", "cyber-safety"),
    ("Android ke hidden developer options jo kaam ke hain", "mobile-apps"),
    ("Laptop garam hota hai to pehle kya check karein", "pc-hardware"),
    ("SSD vs HDD: purane PC ko tez karne ka sahi upgrade", "comparison"),
    ("Upcoming AI apps jo phone ka kaam badal sakte hain", "upcoming"),
    ("Camera phone me megapixel ka sach", "phones"),
    ("5G phone lene se pehle band support kaise check karein", "phones"),
    ("Browser ke 3 extensions jo roz ka kaam asaan karein", "mobile-apps"),
    ("Password manager kyu zaruri hai, simple bhasha me", "cyber-safety"),
    ("Smartwatch ke health features kitne bharosemand hain", "gadgets"),
    ("PC build me paisa kahan lagana chahiye, kahan nahi", "pc-hardware"),
    ("AI photo editor ke free features jo sach me kaam ke hain", "ai-tools"),
    ("Phone storage bharne ki asal wajah aur ilaaj", "tips"),
    ("Upcoming gadgets jo ghar ke kaam asaan kar sakte hain", "upcoming"),
    ("Best budget tablet kis kaam ke liye sahi hai", "comparison"),
]

STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "for", "with", "ka", "ki",
    "ke", "hai", "hain", "me", "mein", "jo", "se", "par", "india", "2026",
}


def tokens(text):
    return {
        t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) > 2 and t not in STOPWORDS
    }


def classify(title, summary=""):
    text = f"{title} {summary}".lower()
    best, best_hits = "tech-news", 0
    for category, words in CATEGORIES.items():
        hits = sum(1 for word in words if word in text)
        if hits > best_hits:
            best, best_hits = category, hits
    return best


def recent_titles(content_dir, limit=45):
    items = library.list_items(content_dir)
    chosen = [
        item for item in items
        if item.get("status") in ("PUBLISHED", "APPROVED", "SCHEDULED")
    ][:limit]
    return [item.get("title", "") for item in chosen]


def novelty_penalty(title, recent):
    mine = tokens(title)
    if not mine or not recent:
        return 0.0
    worst = 0.0
    for old in recent:
        theirs = tokens(old)
        if not theirs:
            continue
        overlap = len(mine & theirs) / max(1, min(len(mine), len(theirs)))
        worst = max(worst, overlap)
    # Near-duplicate titles sink hard; loose same-category overlap only nudges.
    if worst >= 0.65:
        return 6.0
    if worst >= 0.45:
        return 3.5
    if worst >= 0.3:
        return 1.5
    return 0.0


def build_queue(content_dir, limit=12, fresh_items=None):
    recent = recent_titles(content_dir)
    recent_categories = Counter(classify(title) for title in recent[:21])
    candidates = []

    if fresh_items is None:
        fresh_items = news.discover(limit=30, min_score=4.5)
    for item in fresh_items:
        category = classify(item.get("title", ""), item.get("summary", ""))
        base = float(item.get("score", 5.0))
        penalty = novelty_penalty(item.get("title", ""), recent)
        category_penalty = min(2.5, recent_categories.get(category, 0) * 0.35)
        candidates.append({
            "title": item.get("title", ""),
            "category": category,
            "source": item.get("source", ""),
            "url": item.get("link", ""),
            "kind": "fresh-signal",
            "score": round(base - penalty - category_penalty, 2),
            "novelty_penalty": penalty,
            "category_penalty": round(category_penalty, 2),
            "verify": "2 independent sources required before scripting",
        })

    for title, category in SEED_IDEAS:
        penalty = novelty_penalty(title, recent)
        category_penalty = min(2.5, recent_categories.get(category, 0) * 0.35)
        candidates.append({
            "title": title,
            "category": category,
            "source": "Tech Shot seed bank",
            "url": "",
            "kind": "evergreen-seed",
            "score": round(6.2 - penalty - category_penalty, 2),
            "novelty_penalty": penalty,
            "category_penalty": round(category_penalty, 2),
            "verify": "fresh price/spec/source research required before scripting",
        })

    candidates.sort(key=lambda c: c["score"], reverse=True)

    # Diversity pass: first picks take at most one per category, then fill.
    picked, used_categories, seen_titles = [], set(), set()
    for candidate in candidates:
        key = " ".join(sorted(tokens(candidate["title"])))
        if key in seen_titles or candidate["category"] in used_categories:
            continue
        picked.append(candidate)
        used_categories.add(candidate["category"])
        seen_titles.add(key)
        if len(picked) >= limit:
            return picked
    for candidate in candidates:
        key = " ".join(sorted(tokens(candidate["title"])))
        if key in seen_titles:
            continue
        picked.append(candidate)
        seen_titles.add(key)
        if len(picked) >= limit:
            break
    return picked


def save_queue(queue, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rule": "Pick across categories; do not repeat a near-identical topic from the last 14 days; verify with 2 sources.",
        "queue": queue,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
