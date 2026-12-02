"""Dynamic, content-derived SEO metadata for Tech Shot reels.

The publish path calls :func:`generate_metadata` immediately before a reel is
sent to Instagram, Facebook or YouTube.  The generator first analyses the
actual reel content (item title/summary, hook, Roman-Hindi voiceover/transcript
and on-screen scene text).  When a Gemini or Groq API key is configured, that
analysis is sent to the AI provider and the returned metadata is validated
against the content.  If the provider is absent, fails, returns invalid JSON,
or returns unrelated/repetitive metadata, a deterministic content-derived
fallback builds the metadata from the same analysis.

There is deliberately no fixed hashtag/tag set in this module.  Brand or
generic tags such as ``#TechShot``, ``#TechNewsHindi`` and ``#AINews`` are
rejected even if an AI model or an old script suggests them.
"""

import html
import json
import re
import urllib.error
import urllib.request
from collections import Counter, defaultdict


MAX_YOUTUBE_TITLE = 100
MAX_YOUTUBE_TAGS = 15
MAX_YOUTUBE_TAG_CHARS = 500
MAX_INSTAGRAM_CAPTION = 2200
MAX_FACEBOOK_DESCRIPTION = 5000

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the",
    "their", "this", "to", "with", "you", "your",
    # Roman Hindi function words.  Content words such as "best", "under",
    # "price" and product names are intentionally not stopwords.
    "aap", "aapka", "aapke", "aapki", "ab", "agar", "aur", "bhi", "chahiye",
    "hai", "hain", "ho", "hoga", "hogi", "hota", "hoti", "jo", "ka", "kar",
    "karein", "karna", "karo", "kaun", "kaunsa", "kaunsi", "ke", "ki", "ko",
    "kya", "liye", "me", "mein", "mera", "meri", "nahi", "par", "pe", "se",
    "sirf", "to", "wala", "wali", "wale", "ye", "yeh",
    # Hindi number/ordinal words are spoken content, not useful SEO phrases.
    "pehla", "dusra", "teesra", "chautha", "paanchva", "ek", "do", "teen",
    "chaar", "paanch", "chhe", "saat", "aath", "nau", "das", "gyaarah",
    "baarah", "terah", "chaudah", "pandraah", "solah", "satrah", "atharah",
    "unnees", "bees", "teis", "chaubis", "pachees", "adtalis", "chhiyalis",
    "bayalis", "pachaas", "hazaar", "rupaye", "rupees", "rs",
    "naam", "andar", "saath", "milega", "lena", "dekho", "sab", "kuch",
    "kam", "mat", "sau", "sabse", "din", "nabbe", "ninyanve", "zyada",
    "kaam",
}

GENERIC_TERMS = {
    "best", "big", "detail", "details", "example", "follow", "free", "good",
    "hindi", "india", "indian", "latest", "learn", "like", "look", "more",
    "new", "news", "now", "official", "one", "overall", "part", "parts", "reel",
    "value", "cheapest",
    "reels", "review", "short", "shorts", "subscribe", "tech", "test",
    "today", "top", "update", "updates", "video", "videos", "viral",
    "watch", "world",
}

# These are never emitted as hashtags/tags.  A topic-specific phrase that
# happens to contain one of these words can still be used; only the exact
# generic/fixed labels are banned.
BANNED_HASHTAGS = {
    "ai", "ainews", "bharat", "facebook", "follow", "hindi", "india",
    "instagram", "reels", "shorts", "tech", "technews", "technewshindi",
    "techshot", "technology", "trending", "viral", "youtube",
}
BANNED_TAGS = {
    "ai", "ai news", "facebook", "hindi", "india", "instagram", "reels",
    "shorts", "tech", "tech news", "tech news hindi", "tech shot",
    "techshot", "technology", "trending", "viral", "youtube",
}

INTENT_TERMS = {
    "best", "features", "fix", "fixes", "hindi", "india", "kaise",
    "karein", "latest", "news", "price", "review", "update",
}

ACRONYMS = {
    "ai", "amoled", "cmf", "cpu", "fps", "gb", "ghz", "gpu", "gps", "hd",
    "ios", "mah", "mp", "ois", "pc", "poco", "pop", "ram", "rgb", "ryzen",
    "sd", "sdxc", "ssd", "tv", "usb", "vr", "wifi",
}

TOKEN_RE = re.compile(
    r"₹\s?\d[\d,]*(?:\.\d+)?"
    r"|[A-Za-z]+\d+[A-Za-z]*"
    r"|\d+[A-Za-z]+"
    r"|\d[\d,]*(?:\.\d+)?(?:%|gb|mp|mah|ghz|khz|mm|k)?"
    r"|[A-Za-z]+(?:[-'][A-Za-z0-9]+)*",
    re.IGNORECASE,
)
HASHTAG_RE = re.compile(r"#[\w]+", re.UNICODE)


class SeoAiError(RuntimeError):
    """Raised when an optional AI SEO provider cannot produce metadata."""


def _clean_text(value, keep_newlines=False):
    text = html.unescape(str(value or ""))
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("&nbsp;", " ")
    # Remove emoji and other pictographs; keep Hindi, Latin, digits and ₹.
    text = re.sub(
        r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]",
        " ",
        text,
    )
    if keep_newlines:
        lines = []
        for line in text.splitlines():
            line = re.sub(r"\s+", " ", line).strip(" \t\"'")
            if line and not line.upper().startswith("TODO"):
                lines.append(line)
        return "\n".join(lines).strip()
    text = re.sub(r"\s+", " ", text).strip(" \t\"'")
    return text


def _strip_cta(text):
    """Remove brand CTA sentences; they are not topical SEO content."""
    parts = re.split(r"(?<=[.!?])\s+", _clean_text(text))
    kept = []
    for part in parts:
        low = part.lower()
        if "tech shot" in low and any(
            word in low for word in ("follow", "subscribe", "updates ke liye")
        ):
            continue
        if part:
            kept.append(part)
    return " ".join(kept).strip()


def _normalise_token(token):
    token = token.lower().replace(",", "").replace("₹", "").strip("-'")
    token = token.replace("wi-fi", "wifi")
    if token in STOPWORDS:
        return token
    irregular = {
        "phones": "phone",
        "laptops": "laptop",
        "smartwatches": "smartwatch",
        "watches": "watch",
        "modes": "mode",
        "features": "feature",
    }
    if token in irregular:
        return irregular[token]
    if len(token) >= 5 and token.isalpha() and token.endswith("s"):
        token = token[:-1]
    return token


def _tokens(text):
    return [_normalise_token(m.group(0)) for m in TOKEN_RE.finditer(text or "")]


def _is_meaningful(token):
    if not token or token in STOPWORDS:
        return False
    if token in {"ai", "5g", "4k", "8k"}:
        return True
    if len(token) < 2:
        return False
    return True


def _meaningful_tokens(text):
    return [t for t in _tokens(text) if _is_meaningful(t)]


def _normalise_phrase(text):
    return " ".join(_tokens(text))


def _display_phrase(text):
    text = _clean_text(text).strip(" -–—|:;,.!?\"'")
    if text.isupper():
        words = []
        for word in text.split():
            low = word.lower().strip("₹")
            if low in ACRONYMS:
                words.append(word.upper())
            elif re.fullmatch(r"[A-Z]+\d+[A-Z]*|\d+[A-Z]+", word):
                words.append(word)
            else:
                words.append(word.capitalize())
        text = " ".join(words)
    return text


def _clean_title_candidate(text):
    text = _clean_text(text)
    text = re.sub(r"^(?:reel|video)\s*[—–-]\s*", "", text, flags=re.I)
    text = re.sub(r"\s*[—–-]\s*\d+\s+parts?\b.*$", "", text, flags=re.I)
    text = re.sub(r"\s*\(tech shot\)\s*$", "", text, flags=re.I)
    text = re.sub(r"\s*\|\s*tech shot\s*$", "", text, flags=re.I)
    # A YouTube candidate often has "Main keyword | entities".  The first
    # segment is the keyword candidate; entities are analysed separately.
    if "|" in text:
        text = text.split("|", 1)[0]
    return text.strip(" -–—|:;,.!?\"'")


def _content_fields(script, item):
    script = script or {}
    item = item or {}
    scenes = script.get("scenes") or []
    scene_text = " ".join(
        _clean_text(scene.get("text", "")) for scene in scenes
        if isinstance(scene, dict)
    )
    return [
        ("item_title", _clean_title_candidate(item.get("title", "")), 5),
        ("script_title", _clean_title_candidate(script.get("title", "")), 5),
        ("hook", _strip_cta(script.get("hook", "")), 3),
        ("summary", _strip_cta(item.get("summary", "")), 2),
        ("voiceover", _strip_cta(script.get("voiceover", "")), 1),
        ("scenes", _strip_cta(scene_text), 3),
    ]


def _phrase_candidates(fields, weighted_counts):
    """Rank content n-grams by field importance and repetition."""
    best = {}
    for field_name, text, weight in fields:
        if not text:
            continue
        clauses = re.split(r"[.!?;:|,()—–\n]+", text)
        for clause in clauses:
            matches = list(TOKEN_RE.finditer(clause))
            display = [m.group(0) for m in matches]
            normalised = [_normalise_token(t) for t in display]
            for size in range(2, 6):
                for start in range(0, len(display) - size + 1):
                    toks = normalised[start:start + size]
                    if not _is_meaningful(toks[0]) or not _is_meaningful(toks[-1]):
                        continue
                    if sum(t in STOPWORDS for t in toks) > 1:
                        continue
                    meaningful = [t for t in toks if _is_meaningful(t)]
                    if len(meaningful) < 2:
                        continue
                    if all(t in GENERIC_TERMS for t in meaningful):
                        continue
                    if "tech" in toks and "shot" in toks:
                        continue
                    if any(t in {"rs", "rupaye", "rupees"} for t in toks):
                        continue
                    spec_tokens = [
                        t for t in toks
                        if re.fullmatch(r"\d+(?:gb|mp|mah|ghz|khz|mm|k|%)", t)
                    ]
                    if len(spec_tokens) >= 2:
                        continue
                    if re.fullmatch(r"\d[\d,]*", toks[0]):
                        continue
                    numeric_tokens = [
                        t for t in toks if any(ch.isdigit() for ch in t)
                    ]
                    if len(numeric_tokens) >= 3:
                        continue
                    if toks[-1].isdigit() and len(toks) >= 2:
                        previous = toks[-2]
                        is_year = len(toks[-1]) == 4 and toks[-1].startswith("20")
                        if previous not in {"under", "below"} and not is_year:
                            # Reject fragments such as "AMOLED 13" while
                            # keeping model phrases handled as entities.
                            if previous in ACRONYMS or previous in GENERIC_TERMS:
                                continue
                    phrase = _display_phrase(" ".join(display[start:start + size]))
                    key = _normalise_phrase(phrase)
                    score = weight * 2 + size
                    score += sum(min(weighted_counts[t], 12) for t in meaningful) / 4
                    if any(any(ch.isdigit() for ch in t) for t in toks):
                        score += 3
                    if any(t in ACRONYMS for t in toks):
                        score += 2
                    if field_name in ("item_title", "script_title"):
                        score += 8
                    if key not in best or score > best[key][0]:
                        best[key] = (score, phrase)
    ranked = sorted(best.values(), key=lambda pair: pair[0], reverse=True)
    return [phrase for _score, phrase in ranked]


def _entity_candidates(fields, phrases):
    entities = []
    seen = set()

    def add(value):
        value = _clean_text(value)
        # Truncate price/spec tails: "Samsung Galaxy Fit3 Rs 3" and
        # "Ryzen 3 8GB" should become the actual product/entity names.
        value = re.split(
            r"\s+(?:Rs\.?|₹|rupaye|rupees)\b", value, flags=re.I
        )[0]
        value = re.split(
            r"\s+\d+(?:GB|MP|mAh|GHz|mm|K|fps)\b", value, flags=re.I
        )[0]
        if re.match(r"^\d+(?:GB|MP|mAh|GHz|mm|K|fps)\b", value, flags=re.I):
            return
        words = value.split()
        while words and _normalise_token(words[0]) in STOPWORDS:
            words = words[1:]
        value = _display_phrase(" ".join(words))
        key = _normalise_phrase(value)
        toks = _meaningful_tokens(value)
        if not key or key in seen or len(toks) < 1:
            return
        if all(t in GENERIC_TERMS for t in toks):
            return
        if all(
            t in ACRONYMS
            or re.fullmatch(r"\d+(?:gb|mp|mah|ghz|khz|mm|k|%)?", t)
            for t in toks
        ):
            return
        if key in {"tech shot", "follow karo"}:
            return
        if len(toks) == 1:
            token = toks[0]
            # Keep single brands such as Google/OpenAI; reject fragments
            # such as 3a, M36 or 512GB as standalone entities.
            if len(token) < 4 or any(ch.isdigit() for ch in token):
                return
        if any(t in {"rs", "rupaye", "rupees"} for t in toks):
            return
        if len(toks) > 2 and any(t in {"best", "overall"} for t in toks):
            return
        seen.add(key)
        entities.append(value)

    # Capitalised/model sequences in prose fields.  Scene text is handled
    # separately because it is usually all caps.
    pattern = re.compile(
        r"\b(?:[A-Z][A-Za-z]+|[A-Z]{2,}|[A-Za-z]+\d+[A-Za-z]*|\d+[A-Za-z]+)"
        r"(?:\s+(?:[A-Z][A-Za-z]+|[A-Z]{2,}|[A-Za-z]+\d+[A-Za-z]*|"
        r"\d+[A-Za-z]+|\d+|Pro|Max|Ultra|Lite|Air|Edge|One|Watch|Phone|"
        r"Laptop|Stylus|Active|Cyber|Bedrock)){0,4}\b"
    )
    for field_name, text, _weight in fields:
        if field_name == "scenes" or not text:
            continue
        for match in pattern.finditer(text):
            value = match.group(0)
            toks = _tokens(value)
            # Sentence-opening words are not entities by themselves.
            if len(toks) == 1 and toks[0] in GENERIC_TERMS | STOPWORDS:
                continue
            if len(toks) >= 2 or any(any(ch.isdigit() for ch in t) for t in toks):
                add(value)

    # On-screen labels such as "NOTHING PHONE 3A ₹24,999".
    for field_name, text, _weight in fields:
        if field_name != "scenes":
            continue
        for chunk in re.split(r"₹\s?[\d,]+|\bTECH SHOT\b", text, flags=re.I):
            words = [w for w in chunk.split() if _is_meaningful(_normalise_token(w))]
            if 2 <= len(words) <= 5:
                add(" ".join(words[-5:]))

    # Ranked phrases containing a model/acronym are useful entities too.
    for phrase in phrases:
        toks = _tokens(phrase)
        if any(any(ch.isdigit() for ch in t) or t in ACRONYMS for t in toks):
            add(phrase)
    # Prefer specific entities over subsets, e.g. Nothing Phone 3a over
    # Nothing Phone.
    specific = []
    for entity in entities:
        toks = set(_meaningful_tokens(entity))
        if any(
            toks < set(_meaningful_tokens(other))
            for other in entities if other != entity
        ):
            continue
        if entity not in specific:
            specific.append(entity)
    return specific[:12]


def _choose_main_keyword(script, item, fields, phrases, corpus_tokens):
    candidates = []
    script = script or {}
    item = item or {}
    raw_candidates = [
        (item.get("title", ""), 30),
        (script.get("title", ""), 28),
        (script.get("caption_youtube_title", ""), 18),
    ]
    hook = _strip_cta(script.get("hook", ""))
    if hook:
        raw_candidates.append((re.split(r"[?!]", hook)[0], 8))

    for raw, priority in raw_candidates:
        candidate = _clean_title_candidate(raw)
        if not candidate:
            continue
        toks = _meaningful_tokens(candidate)
        if len(toks) < 2:
            continue
        overlap = sum(1 for t in toks if t in corpus_tokens)
        generic_ratio = sum(1 for t in toks if t in GENERIC_TERMS) / len(toks)
        score = priority + overlap * 2 - generic_ratio * 20
        if 2 <= len(candidate.split()) <= 9:
            score += 18
        elif len(candidate.split()) > 12:
            score -= 25
        if any(any(ch.isdigit() for ch in t) for t in toks):
            score += 4
        candidates.append((score, _display_phrase(candidate)))

    if candidates:
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        best_score, best = candidates[0]
        if best_score >= 35 and len(best.split()) <= 10:
            return best

    # Long/generic titles fall back to the strongest grounded phrase.  Prefer
    # a phrase from the title/hook over a random repeated fragment.
    for phrase in phrases:
        toks = _meaningful_tokens(phrase)
        if 2 <= len(phrase.split()) <= 7 and not all(
            t in GENERIC_TERMS for t in toks
        ):
            return phrase
    if candidates:
        return candidates[0][1]
    return "Tech Update"


def _dedupe_phrases(phrases, limit, exclude=(), allow_subset=False):
    selected = []
    selected_keys = {_normalise_phrase(p) for p in exclude}
    exclude_token_sets = [
        set(_meaningful_tokens(p)) for p in exclude if _meaningful_tokens(p)
    ]
    selected_token_sets = []
    for phrase in phrases:
        phrase = _display_phrase(phrase)
        key = _normalise_phrase(phrase)
        toks = set(_meaningful_tokens(phrase))
        if not key or key in selected_keys or len(toks) < 1:
            continue
        if not allow_subset and any(
            toks <= excluded for excluded in exclude_token_sets
        ):
            continue
        # Avoid near-identical keyword stuffing such as three phrases that
        # are all subsets of one another.  Search terms opt out because
        # intent variants intentionally extend the main keyword.
        if not allow_subset and any(
            toks <= old or old <= toks for old in selected_token_sets
        ):
            continue
        selected.append(phrase)
        selected_keys.add(key)
        selected_token_sets.append(toks)
        if len(selected) >= limit:
            break
    return selected


def _key_points(script, item):
    script = script or {}
    item = item or {}
    points = []
    voiceover = _strip_cta(script.get("voiceover", ""))
    hook_tokens = set(_meaningful_tokens(script.get("hook", "")))
    for sentence in re.split(r"(?<=[.!?])\s+", voiceover):
        sentence = _clean_text(sentence)
        if not sentence:
            continue
        sentence_tokens = set(_meaningful_tokens(sentence))
        if hook_tokens and sentence_tokens:
            overlap = len(sentence_tokens & hook_tokens) / len(sentence_tokens)
            if overlap >= 0.65:
                continue
        if len(sentence.split()) < 4:
            continue
        sentence = sentence[:220].rstrip()
        if sentence and sentence[-1] not in ".!?":
            sentence += "."
        points.append(sentence)
    if len(points) < 3:
        summary = _strip_cta(item.get("summary", ""))
        for clause in re.split(r";\s*", summary):
            clause = _clean_text(clause)
            if len(clause.split()) >= 5 and clause not in points:
                clause = clause[:220].rstrip()
                if clause and clause[-1] not in ".!?":
                    clause += "."
                points.append(clause)
    return _dedupe_phrases(points, 5)


def _source_names(script, item):
    names = []
    for source in list((item or {}).get("sources") or []) + list(
        (script or {}).get("sources") or []
    ):
        if not isinstance(source, dict):
            continue
        name = _clean_text(source.get("name", ""))
        name = re.split(r"\s+[—–-]\s+", name)[0].strip()
        if name and name.lower() not in {"unknown", "google news"}:
            if name not in names:
                names.append(name)
    return names[:3]


def analyze_content(script, item=None):
    """Analyse the actual reel content and identify grounded SEO terms."""
    fields = _content_fields(script, item)
    weighted_counts = Counter()
    corpus_tokens = set()
    for _name, text, weight in fields:
        for token in _meaningful_tokens(text):
            weighted_counts[token] += weight
            corpus_tokens.add(token)

    phrases = _phrase_candidates(fields, weighted_counts)
    entities = _entity_candidates(fields, phrases)
    main_keyword = _choose_main_keyword(
        script, item, fields, phrases, corpus_tokens
    )
    main_tokens = set(_meaningful_tokens(main_keyword))
    entities = [
        entity for entity in entities
        if not (
            set(_meaningful_tokens(entity)) <= main_tokens
            or main_tokens <= set(_meaningful_tokens(entity))
        )
    ]

    related_pool = []
    related_pool.extend(entities)
    related_pool.extend(phrases)
    def related_phrase_ok(phrase):
        toks = _meaningful_tokens(phrase)
        if not toks or len(phrase.split()) > 4:
            return False
        if any(t in STOPWORDS for t in _tokens(phrase)):
            return False
        if any(t in {"rs", "rupaye", "rupees"} for t in toks):
            return False
        if re.match(r"^\d+(?:GB|MP|mAh|GHz|mm|K|fps)\b", phrase, flags=re.I):
            return False
        if all(
            t in GENERIC_TERMS
            or t in ACRONYMS
            or re.fullmatch(r"\d+(?:gb|mp|mah|ghz|khz|mm|k|%)?", t)
            for t in toks
        ):
            return False
        if toks[-1] in {"best", "overall", "value", "cheapest"}:
            return False
        if toks[0] == "best" and len(toks) <= 2:
            return False
        return True

    related_pool = [phrase for phrase in related_pool if related_phrase_ok(phrase)]
    related = _dedupe_phrases(related_pool, 12, exclude=[main_keyword])
    if len(related) < 8:
        # Important single concepts (camera, telephoto, battery, router...)
        # are useful only when phrase extraction is sparse.
        concepts = []
        for token, _count in weighted_counts.most_common(30):
            if (
                token not in GENERIC_TERMS
                and token not in STOPWORDS
                and len(token) >= 4
                and not any(ch.isdigit() for ch in token)
            ):
                concepts.append(
                    token.capitalize() if token not in ACRONYMS
                    else token.upper()
                )
        related = _dedupe_phrases(
            related + concepts, 12, exclude=[main_keyword]
        )

    corpus_text = " ".join(text for _name, text, _weight in fields).lower()
    search_terms = [main_keyword.lower()]
    hook = _strip_cta((script or {}).get("hook", ""))
    if hook and "?" in hook:
        question = _clean_text(hook.split("?", 1)[0]).lower()
        if 3 <= len(question.split()) <= 10:
            search_terms.append(question)
    has_price_context = any(
        marker in corpus_text
        for marker in ("₹", "rs ", "rupaye", "price", "under")
    )
    if has_price_context:
        if main_keyword.lower().endswith("india"):
            search_terms.append(f"{main_keyword.lower()} price")
        elif "india" in corpus_tokens:
            search_terms.append(f"{main_keyword.lower()} price in india")
        else:
            search_terms.append(f"{main_keyword.lower()} price")
    for entity in entities[:6]:
        entity_tokens = _meaningful_tokens(entity)
        if (
            has_price_context
            and len(entity_tokens) >= 2
            and not re.match(r"^[A-Z]{4,}\s+\d+", entity)
            and not any(t in {"best", "overall"} for t in entity_tokens)
        ):
            search_terms.append(f"{entity.lower()} price")
    if any(word in corpus_text for word in ("kaise", "fix", "slow", "problem")):
        topic = " ".join(_meaningful_tokens(main_keyword)[:4])
        if topic:
            search_terms.append(f"{topic} kaise karein")
            search_terms.append(f"{topic} fix")
    search_terms.extend(
        p.lower() for p in related[:8]
        if len(_meaningful_tokens(p)) >= 2
    )
    search_terms = _dedupe_phrases(search_terms, 12, allow_subset=True)

    content_terms = [
        token for token, _count in weighted_counts.most_common(80)
        if token not in GENERIC_TERMS
    ]
    return {
        "main_keyword": main_keyword,
        "related_keywords": related,
        "search_terms": search_terms,
        "entities": entities,
        "key_points": _key_points(script, item),
        "content_terms": content_terms,
        "sources": _source_names(script, item),
    }


def _split_hashtag_word(word):
    return re.findall(
        r"[A-Z]+(?=[A-Z][a-z])|[A-Za-z]+\d+[A-Za-z]*|"
        r"[A-Z]?[a-z]+|[A-Z]+|\d+[A-Za-z]*",
        word or "",
    )


def _hashtag_from_phrase(phrase):
    parts = []
    for word in re.findall(r"[A-Za-z0-9]+", phrase or ""):
        parts.extend(_split_hashtag_word(word))
    cleaned = []
    for part in parts:
        low = part.lower()
        if low in STOPWORDS:
            continue
        if low in ACRONYMS:
            cleaned.append(low.upper())
        elif re.fullmatch(r"[A-Za-z]+\d+[A-Za-z]*", part):
            # Preserve model forms such as X7, Fit3, S25 and A35.
            cleaned.append(part[:1].upper() + part[1:])
        elif part.isdigit():
            cleaned.append(part)
        else:
            cleaned.append(part.capitalize())
    tag = "".join(cleaned)
    if not tag or len(tag) > 38 or len(tag) < 4:
        return ""
    if tag.lower() in BANNED_HASHTAGS:
        return ""
    if re.search(r"(?:Rs|Rupaye|Rupees)\d*$", tag, flags=re.I):
        return ""
    if re.fullmatch(r"\d+(?:GB|MP|mAh|GHz|mm|K)?", tag, flags=re.I):
        return ""
    return "#" + tag


def _phrase_is_relevant(phrase, analysis):
    toks = [t for t in _meaningful_tokens(phrase) if t not in INTENT_TERMS]
    if not toks:
        return False
    grounded = set(analysis.get("content_terms") or [])
    grounded.update(_meaningful_tokens(analysis.get("main_keyword", "")))
    for value in list(analysis.get("related_keywords") or []) + list(
        analysis.get("entities") or []
    ):
        grounded.update(_meaningful_tokens(value))
    hits = sum(1 for t in toks if t in grounded)
    return hits >= 1 and hits / len(toks) >= 0.5


def _hashtag_parts(hashtag):
    body = hashtag.lstrip("#")
    parts = re.findall(
        r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|"
        r"[A-Za-z]+\d+[A-Za-z]*|\d+[a-z]*|[A-Z]+",
        body,
    )
    split_parts = []
    for part in parts:
        match = re.fullmatch(r"([A-Za-z]{2,})(\d+[A-Za-z]*)", part)
        if match:
            split_parts.extend(match.groups())
        else:
            split_parts.append(part)
    return split_parts


def _hashtag_is_relevant(hashtag, analysis):
    return _phrase_is_relevant(" ".join(_hashtag_parts(hashtag)), analysis)


def _filter_hashtags(values, analysis, limit):
    selected = []
    seen = set()
    for value in values or []:
        raw = _clean_text(value)
        candidates = HASHTAG_RE.findall(raw) or [raw]
        for candidate in candidates:
            body = candidate.lstrip("#")
            if candidate.startswith("#") and re.fullmatch(r"[A-Za-z0-9]+", body):
                # Preserve a valid AI/script hashtag exactly instead of
                # mangling CamelCase/model names during conversion.
                tag = "#" + body
                if (
                    len(body) < 4
                    or body.lower() in BANNED_HASHTAGS
                    or re.search(r"(?:Rs|Rupaye|Rupees)\d*$", body, flags=re.I)
                ):
                    continue
            else:
                tag = _hashtag_from_phrase(body)
            if not tag:
                continue
            key = tag.lower()
            if key in seen or not _hashtag_is_relevant(tag, analysis):
                continue
            selected.append(tag)
            seen.add(key)
            if len(selected) >= limit:
                return selected
    return selected


def _hashtag_token_set(tag):
    return set(_meaningful_tokens(" ".join(_hashtag_parts(tag))))


def _hashtag_pool(analysis, candidate_hashtags=None):
    pool = []

    def add(tag):
        if not tag or tag.lower() in {existing.lower() for existing in pool}:
            return
        if not _hashtag_is_relevant(tag, analysis):
            return
        toks = _hashtag_token_set(tag)
        for index, existing in enumerate(pool):
            existing_toks = _hashtag_token_set(existing)
            if toks <= existing_toks:
                return
            if existing_toks < toks:
                # Prefer the more specific entity hashtag, e.g.
                # #NothingPhone3a over #NothingPhone.
                pool[index] = tag
                return
        pool.append(tag)

    add(_hashtag_from_phrase(analysis["main_keyword"]))
    for tag in _filter_hashtags(candidate_hashtags, analysis, 12):
        add(tag)
    phrases = list(analysis.get("entities") or [])
    phrases.extend(analysis.get("related_keywords") or [])
    # Search-intent phrases such as "<phone> price" are tags/search terms,
    # not hashtags.
    for phrase in phrases:
        if len(_meaningful_tokens(phrase)) < 2:
            continue
        if re.match(r"^[A-Z]{4,}\s+\d+", phrase):
            continue
        add(_hashtag_from_phrase(phrase))
    return pool


def _avoid_previous_set(tags, pool, previous_tags):
    if not previous_tags or {t.lower() for t in tags} != {
        t.lower() for t in previous_tags
    }:
        return tags
    alternatives = [t for t in pool if t not in tags]
    if alternatives and tags:
        return tags[:-1] + [alternatives[0]]
    if len(tags) > 1:
        return tags[:-1]
    return tags


def _platform_hashtags(analysis, candidate_hashtags=None, previous=None):
    pool = _hashtag_pool(analysis, candidate_hashtags)
    previous = previous or {}
    instagram = pool[:10]
    # Different count/order/subset per platform; never copy one list verbatim.
    facebook_order = [0, 2, 4, 1, 3, 5, 6]
    facebook = [pool[i] for i in facebook_order if i < len(pool)][:5]
    youtube_order = [0, 1, 3, 5, 2, 4]
    youtube = [pool[i] for i in youtube_order if i < len(pool)][:4]
    instagram = _avoid_previous_set(
        instagram, pool,
        ((previous.get("instagram") or {}).get("hashtags") or []),
    )
    facebook = _avoid_previous_set(
        facebook, pool,
        ((previous.get("facebook") or {}).get("hashtags") or []),
    )
    youtube = _avoid_previous_set(
        youtube, pool,
        ((previous.get("youtube") or {}).get("hashtags") or []),
    )
    return {
        "instagram": instagram,
        "facebook": facebook,
        "youtube": youtube,
    }


def _filter_tags(values, analysis, limit=MAX_YOUTUBE_TAGS):
    selected = []
    seen = set()
    total_chars = 0
    for value in values or []:
        tag = _clean_text(value).lstrip("#").strip(" ,")
        key = _normalise_phrase(tag)
        if not tag or not key or key in seen or key in BANNED_TAGS:
            continue
        if not _phrase_is_relevant(tag, analysis):
            continue
        extra = len(tag) + (1 if selected else 0)
        if total_chars + extra > MAX_YOUTUBE_TAG_CHARS:
            continue
        selected.append(tag)
        seen.add(key)
        total_chars += extra
        if len(selected) >= limit:
            break
    return selected


def _youtube_tags(analysis, candidate_tags=None):
    pool = []
    pool.extend(candidate_tags or [])
    pool.append(analysis["main_keyword"].lower())
    pool.extend(
        p.lower() for p in analysis.get("related_keywords") or []
        if len(_meaningful_tokens(p)) >= 2
    )
    pool.extend(analysis.get("search_terms") or [])
    pool.extend(e.lower() for e in analysis.get("entities") or [])
    return _filter_tags(pool, analysis)


def _clean_youtube_text(text):
    return (
        _clean_text(text, keep_newlines=True)
        .replace(" > ", ", ")
        .replace(">", "")
        .replace(" < ", ", ")
        .replace("<", "")
    )


def _truncate_title(title, main_keyword):
    title = _clean_youtube_text(title).replace("\n", " ")
    title = re.sub(r"\s+", " ", title).strip()
    if len(title) <= MAX_YOUTUBE_TITLE:
        return title
    cut = title[:MAX_YOUTUBE_TITLE].rsplit(" ", 1)[0].rstrip(" |,-")
    if not cut.lower().startswith(main_keyword.lower()):
        cut = main_keyword[:MAX_YOUTUBE_TITLE].rstrip()
    return cut


def _starts_with_main(text, main_keyword):
    return _normalise_phrase(text).startswith(_normalise_phrase(main_keyword))


def _ensure_starts_with_main(text, main_keyword, separator=" — "):
    text = _clean_text(text, keep_newlines=True)
    if _starts_with_main(text, main_keyword):
        # Normalise the opening to the exact main keyword spelling.
        pattern = re.compile(
            r"^" + re.escape(main_keyword), re.IGNORECASE
        )
        return pattern.sub(main_keyword, text, count=1)
    if not text:
        return main_keyword
    return f"{main_keyword}{separator}{text}"


def _candidate_from_script(script):
    script = script or {}
    return {
        "title": script.get("caption_youtube_title", ""),
        "description": script.get("caption_youtube_description", ""),
        "instagram_caption": script.get("caption_instagram", ""),
        "hashtags": script.get("hashtags") or [],
    }


def _candidate_detail(candidate, analysis):
    """Return relevant AI/script detail text, stripped of fixed metadata."""
    text = _clean_text((candidate or {}).get("description", ""), keep_newlines=True)
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        low = line.lower().strip()
        if low.startswith(("title:", "topics:", "sources:")):
            continue
        if "tech shot ko subscribe" in low or "tech shot ko follow" in low:
            continue
        line = HASHTAG_RE.sub("", line).strip()
        if line:
            lines.append(line)
    detail = " ".join(lines)
    detail = re.sub(r"\s+", " ", detail).strip()
    if len(detail) < 60 or not _phrase_is_relevant(detail[:240], analysis):
        return ""
    return detail[:900]


def _generated_title(analysis, candidate_title=""):
    main = analysis["main_keyword"]
    candidate_title = _clean_youtube_text(candidate_title).replace("\n", " ")
    if (
        candidate_title
        and _starts_with_main(candidate_title, main)
        and _phrase_is_relevant(candidate_title, analysis)
    ):
        return _truncate_title(candidate_title, main)
    details = []
    for value in list(analysis.get("entities") or []) + list(
        analysis.get("related_keywords") or []
    ):
        if _normalise_phrase(value) == _normalise_phrase(main):
            continue
        if value not in details:
            details.append(value)
        if len(details) >= 3:
            break
    title = main
    if details:
        title = f"{main} | {', '.join(details)}"
    return _truncate_title(title, main)


def _detail_text(script, item, analysis, candidate=None):
    detail = _candidate_detail(candidate, analysis)
    if detail:
        return detail
    summary = _strip_cta((item or {}).get("summary", ""))
    if len(summary) >= 60 and _phrase_is_relevant(summary[:240], analysis):
        return summary[:900]
    points = analysis.get("key_points") or []
    if points:
        return " ".join(points)[:900]
    return _strip_cta((script or {}).get("voiceover", ""))[:900]


def _deterministic_metadata(script, item, analysis, previous=None,
                            candidate=None, source="content_analysis"):
    main = analysis["main_keyword"]
    candidate = candidate or {}
    hashtags = _platform_hashtags(
        analysis, candidate.get("hashtags"), previous=previous
    )
    tags = _youtube_tags(analysis, candidate.get("tags"))
    title = _generated_title(analysis, candidate.get("title", ""))
    detail = _detail_text(script, item, analysis, candidate)
    points = analysis.get("key_points") or []
    related = analysis.get("related_keywords") or []
    search_terms = analysis.get("search_terms") or []

    youtube_lines = [_ensure_starts_with_main(detail or main, main, ": ")]
    if related:
        youtube_lines.append(
            "Is video me " + ", ".join(related[:5]) + " par detail hai."
        )
    if search_terms:
        youtube_lines.append("Topics: " + ", ".join(search_terms[:6]) + ".")
    if analysis.get("sources"):
        youtube_lines.append("Sources: " + ", ".join(analysis["sources"]) + ".")
    youtube_lines.append(
        "Tech Shot ko subscribe karo — tech updates simple Hindi me."
    )
    if hashtags["youtube"]:
        youtube_lines.append(" ".join(hashtags["youtube"]))
    youtube_description = _clean_youtube_text("\n\n".join(youtube_lines))

    hook = _strip_cta((script or {}).get("hook", ""))
    instagram_lines = [main]
    if hook and _normalise_phrase(hook) != _normalise_phrase(main):
        instagram_lines.append(hook)
    for point in points[:3]:
        instagram_lines.append("• " + point)
    instagram_lines.append("Aapka pick kaunsa hai? Comment me batao.")
    if hashtags["instagram"]:
        instagram_lines.append(" ".join(hashtags["instagram"]))
    instagram_caption = "\n\n".join(instagram_lines)[:MAX_INSTAGRAM_CAPTION]

    facebook_detail = detail or (points[0] if points else main)
    facebook_lines = [_ensure_starts_with_main(facebook_detail, main, " — ")]
    if len(points) > 1:
        facebook_lines.append(" ".join(points[1:3]))
    facebook_lines.append(
        "Aapke hisaab se sabse kaam ki baat kaunsi lagi? Comment me batao."
    )
    if hashtags["facebook"]:
        facebook_lines.append(" ".join(hashtags["facebook"]))
    facebook_description = "\n\n".join(facebook_lines)[:MAX_FACEBOOK_DESCRIPTION]

    metadata = {
        "analysis": analysis,
        "main_keyword": main,
        "related_keywords": related,
        "search_terms": search_terms,
        "youtube": {
            "title": title,
            "description": youtube_description,
            "tags": tags,
            "hashtags": hashtags["youtube"],
        },
        "instagram": {
            "caption": instagram_caption,
            "hashtags": hashtags["instagram"],
        },
        "facebook": {
            "description": facebook_description,
            "hashtags": hashtags["facebook"],
        },
        "generation_source": source,
        "validation_problems": [],
    }
    metadata["validation_problems"] = validate_metadata(
        metadata, script=script, item=item, previous_metadata=previous
    )
    return metadata


def _normalise_ai_candidate(candidate, script, item, analysis, previous=None):
    if not isinstance(candidate, dict):
        return None
    main = _display_phrase(candidate.get("main_keyword") or analysis["main_keyword"])
    if len(_meaningful_tokens(main)) < 2 or not _phrase_is_relevant(main, analysis):
        return None

    # Use the AI's grounded main keyword for this candidate, while retaining
    # the deterministic analysis for relevance checks and repair/fill-in.
    candidate_analysis = dict(analysis)
    candidate_analysis["main_keyword"] = main
    related = _dedupe_phrases(
        [p for p in candidate.get("related_keywords") or []
         if _phrase_is_relevant(str(p), analysis)],
        12,
        exclude=[main],
    )
    if len(related) < 3:
        related = _dedupe_phrases(
            related + list(analysis.get("related_keywords") or []),
            12,
            exclude=[main],
        )
    search_terms = _dedupe_phrases(
        [p for p in candidate.get("search_terms") or []
         if _phrase_is_relevant(str(p), analysis)],
        12,
        allow_subset=True,
    )
    if len(search_terms) < 3:
        search_terms = _dedupe_phrases(
            search_terms + list(analysis.get("search_terms") or []),
            12,
            allow_subset=True,
        )
    candidate_analysis["related_keywords"] = related
    candidate_analysis["search_terms"] = search_terms

    fallback = _deterministic_metadata(
        script, item, candidate_analysis, previous=previous,
        source="content_fallback",
    )
    youtube = candidate.get("youtube") or {}
    instagram = candidate.get("instagram") or {}
    facebook = candidate.get("facebook") or {}

    title = _clean_youtube_text(youtube.get("title", "")).replace("\n", " ")
    if not title or not _phrase_is_relevant(title, analysis):
        title = fallback["youtube"]["title"]
    else:
        title = _truncate_title(
            _ensure_starts_with_main(title, main, " | "), main
        )

    youtube_description = _clean_youtube_text(youtube.get("description", ""))
    if not youtube_description or not _phrase_is_relevant(
        youtube_description[:300], analysis
    ):
        youtube_description = fallback["youtube"]["description"]
    else:
        youtube_description = _ensure_starts_with_main(
            youtube_description, main, ": "
        )

    instagram_caption = _clean_text(
        instagram.get("caption", ""), keep_newlines=True
    )
    if not instagram_caption or not _phrase_is_relevant(
        instagram_caption[:300], analysis
    ):
        instagram_caption = fallback["instagram"]["caption"]
    else:
        instagram_caption = _ensure_starts_with_main(
            instagram_caption, main, "\n"
        )[:MAX_INSTAGRAM_CAPTION]

    facebook_description = _clean_text(
        facebook.get("description", ""), keep_newlines=True
    )
    if not facebook_description or not _phrase_is_relevant(
        facebook_description[:300], analysis
    ):
        facebook_description = fallback["facebook"]["description"]
    else:
        facebook_description = _ensure_starts_with_main(
            facebook_description, main, " — "
        )[:MAX_FACEBOOK_DESCRIPTION]

    # Platform copy must not be identical.  Repair any copy-paste with the
    # platform-specific deterministic version.
    if _normalise_phrase(instagram_caption) == _normalise_phrase(facebook_description):
        facebook_description = fallback["facebook"]["description"]
    if _normalise_phrase(youtube_description) == _normalise_phrase(instagram_caption):
        instagram_caption = fallback["instagram"]["caption"]
    if _normalise_phrase(youtube_description) == _normalise_phrase(facebook_description):
        facebook_description = fallback["facebook"]["description"]

    candidate_hashtags = []
    candidate_hashtags.extend(instagram.get("hashtags") or [])
    candidate_hashtags.extend(facebook.get("hashtags") or [])
    candidate_hashtags.extend(youtube.get("hashtags") or [])
    hashtags = _platform_hashtags(
        candidate_analysis, candidate_hashtags, previous=previous
    )
    # Prefer the AI's own platform hashtag choices when they survive the
    # relevance/fixed-tag filter; fill from the grounded pool if needed.
    for platform, values, limit in (
        ("instagram", instagram.get("hashtags"), 10),
        ("facebook", facebook.get("hashtags"), 5),
        ("youtube", youtube.get("hashtags"), 4),
    ):
        chosen = _filter_hashtags(values, candidate_analysis, limit)
        for tag in hashtags[platform]:
            if tag not in chosen and len(chosen) < limit:
                chosen.append(tag)
        hashtags[platform] = _avoid_previous_set(
            chosen, _hashtag_pool(candidate_analysis, candidate_hashtags),
            ((previous or {}).get(platform) or {}).get("hashtags") or [],
        )

    tags = _youtube_tags(candidate_analysis, youtube.get("tags"))
    provider = str(candidate.get("_provider") or "ai").lower()
    metadata = {
        "analysis": candidate_analysis,
        "main_keyword": main,
        "related_keywords": related,
        "search_terms": search_terms,
        "youtube": {
            "title": title,
            "description": youtube_description,
            "tags": tags,
            "hashtags": hashtags["youtube"],
        },
        "instagram": {
            "caption": instagram_caption,
            "hashtags": hashtags["instagram"],
        },
        "facebook": {
            "description": facebook_description,
            "hashtags": hashtags["facebook"],
        },
        "generation_source": f"{provider}_ai+content_validation",
        "validation_problems": [],
    }
    metadata["validation_problems"] = validate_metadata(
        metadata, script=script, item=item, previous_metadata=previous
    )
    if metadata["validation_problems"]:
        return None
    return metadata


def validate_metadata(metadata, script=None, item=None, previous_metadata=None):
    """Final pre-publish check for relevance, repetition and platform fit."""
    problems = []
    if not isinstance(metadata, dict):
        return ["SEO metadata is missing."]
    analysis = metadata.get("analysis") or analyze_content(script, item)
    main = metadata.get("main_keyword") or analysis.get("main_keyword", "")
    if not main:
        problems.append("Main keyword is missing.")
    elif not _phrase_is_relevant(main, analysis):
        problems.append("Main keyword is not grounded in the video content.")

    youtube = metadata.get("youtube") or {}
    instagram = metadata.get("instagram") or {}
    facebook = metadata.get("facebook") or {}

    if not _starts_with_main(youtube.get("title", ""), main):
        problems.append("YouTube title does not start with the main keyword.")
    if len(youtube.get("title", "")) > MAX_YOUTUBE_TITLE:
        problems.append("YouTube title is longer than 100 characters.")
    if not _starts_with_main(youtube.get("description", ""), main):
        problems.append("YouTube description does not start with the main keyword.")
    if not _starts_with_main(instagram.get("caption", ""), main):
        problems.append("Instagram caption does not start with the main keyword.")
    if not _starts_with_main(facebook.get("description", ""), main):
        problems.append("Facebook description does not start with the main keyword.")
    if len(instagram.get("caption", "")) > MAX_INSTAGRAM_CAPTION:
        problems.append("Instagram caption is too long.")
    if len(facebook.get("description", "")) > MAX_FACEBOOK_DESCRIPTION:
        problems.append("Facebook description is too long.")

    platform_texts = {
        "youtube": _normalise_phrase(youtube.get("description", "")),
        "instagram": _normalise_phrase(instagram.get("caption", "")),
        "facebook": _normalise_phrase(facebook.get("description", "")),
    }
    if len(set(platform_texts.values())) != 3:
        problems.append("Platform metadata is copy-pasted instead of platform-specific.")

    for platform, values in (
        ("youtube", youtube.get("hashtags") or []),
        ("instagram", instagram.get("hashtags") or []),
        ("facebook", facebook.get("hashtags") or []),
    ):
        lowered = [str(v).lower() for v in values]
        if len(lowered) != len(set(lowered)):
            problems.append(f"{platform} hashtags contain duplicates.")
        for tag in values:
            if str(tag).lstrip("#").lower() in BANNED_HASHTAGS:
                problems.append(f"{platform} uses fixed/generic hashtag {tag}.")
            elif not _hashtag_is_relevant(str(tag), analysis):
                problems.append(f"{platform} hashtag {tag} is unrelated to the content.")
        previous_tags = (
            ((previous_metadata or {}).get(platform) or {}).get("hashtags") or []
        )
        if previous_tags and {t.lower() for t in values} == {
            str(t).lower() for t in previous_tags
        }:
            problems.append(f"{platform} hashtag set repeats the previous video.")

    tags = youtube.get("tags") or []
    tag_keys = [_normalise_phrase(str(t)) for t in tags]
    if len(tag_keys) != len(set(tag_keys)):
        problems.append("YouTube tags contain duplicates.")
    if len(tags) > MAX_YOUTUBE_TAGS:
        problems.append("YouTube has more than 15 tags.")
    if sum(len(str(t)) for t in tags) + max(0, len(tags) - 1) > MAX_YOUTUBE_TAG_CHARS:
        problems.append("YouTube tags exceed 500 characters.")
    for tag in tags:
        if _normalise_phrase(str(tag)) in BANNED_TAGS:
            problems.append(f"YouTube uses fixed/generic tag {tag}.")
        elif not _phrase_is_relevant(str(tag), analysis):
            problems.append(f"YouTube tag {tag} is unrelated to the content.")

    for label, values in (
        ("related keyword", metadata.get("related_keywords") or []),
        ("search term", metadata.get("search_terms") or []),
    ):
        keys = [_normalise_phrase(str(v)) for v in values]
        if len(keys) != len(set(keys)):
            problems.append(f"{label}s contain duplicates.")
        for value in values:
            if not _phrase_is_relevant(str(value), analysis):
                problems.append(f"{label} {value} is unrelated to the content.")
    return problems


def _ai_prompt(analysis, script, item, previous_metadata=None):
    script = script or {}
    item = item or {}
    previous_hashtags = []
    if previous_metadata:
        for platform in ("instagram", "facebook", "youtube"):
            previous_hashtags.extend(
                ((previous_metadata.get(platform) or {}).get("hashtags") or [])
            )
    content = {
        "item_title": item.get("title", ""),
        "summary": item.get("summary", ""),
        "script_title": script.get("title", ""),
        "hook": script.get("hook", ""),
        "voiceover_transcript": script.get("voiceover", ""),
        "scene_text": [
            scene.get("text", "") for scene in script.get("scenes") or []
            if isinstance(scene, dict)
        ],
        "grounded_analysis": {
            "suggested_main_keyword": analysis.get("main_keyword"),
            "related_keywords": analysis.get("related_keywords"),
            "search_terms": analysis.get("search_terms"),
            "entities": analysis.get("entities"),
            "key_points": analysis.get("key_points"),
        },
        "previous_video_hashtags_to_not_repeat_as_a_set": previous_hashtags,
    }
    return (
        "You generate SEO metadata for one Hindi tech short video. Analyse "
        "only the actual content below. Return strict JSON only, no markdown.\n\n"
        "Rules:\n"
        "1. Choose one main keyword grounded in the content.\n"
        "2. YouTube title, YouTube description, Instagram caption and "
        "Facebook description must each start with that exact main keyword.\n"
        "3. Identify related keywords and audience search terms separately.\n"
        "4. Hashtags and YouTube tags must be unique and directly relevant. "
        "Never use fixed/generic tags such as #TechShot, #TechNewsHindi, "
        "#AINews, #Shorts, #Reels, #Viral or #Trending.\n"
        "5. Optimise separately for YouTube, Instagram and Facebook; do not "
        "copy-paste the same text or hashtag list across platforms.\n"
        "6. Do not invent prices, specs, dates or claims not in the content.\n"
        "7. YouTube title <=100 characters, <=15 tags, tags total <=500 chars.\n\n"
        "JSON schema:\n"
        "{\n"
        '  "main_keyword": "...",\n'
        '  "related_keywords": ["..."],\n'
        '  "search_terms": ["..."],\n'
        '  "youtube": {"title": "...", "description": "...", '
        '"tags": ["..."], "hashtags": ["#..."]},\n'
        '  "instagram": {"caption": "...", "hashtags": ["#..."]},\n'
        '  "facebook": {"description": "...", "hashtags": ["#..."]}\n'
        "}\n\nCONTENT:\n"
        + json.dumps(content, ensure_ascii=False)
    )


def _post_json(url, payload, headers, timeout):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise SeoAiError(f"AI SEO request failed: {exc.__class__.__name__}") from exc


def _extract_json_object(text):
    text = _clean_text(text, keep_newlines=True)
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise SeoAiError("AI SEO response did not contain JSON.")
    try:
        return json.loads(text[start:end + 1])
    except ValueError as exc:
        raise SeoAiError("AI SEO response contained invalid JSON.") from exc


def _gemini_candidate(api_key, model, timeout, prompt):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 2200,
            "responseMimeType": "application/json",
        },
    }
    data = _post_json(url, payload, {"x-goog-api-key": api_key}, timeout)
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts)
    except (KeyError, IndexError, TypeError) as exc:
        raise SeoAiError("Gemini SEO response had no candidate text.") from exc
    candidate = _extract_json_object(text)
    candidate["_provider"] = "gemini"
    return candidate


def _groq_candidate(api_key, model, timeout, prompt):
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "Return strict JSON only for SEO metadata generation.",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 2200,
        "response_format": {"type": "json_object"},
    }
    data = _post_json(
        "https://api.groq.com/openai/v1/chat/completions",
        payload,
        {"Authorization": f"Bearer {api_key}"},
        timeout,
    )
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise SeoAiError("Groq SEO response had no candidate text.") from exc
    candidate = _extract_json_object(text)
    candidate["_provider"] = "groq"
    return candidate


def configured_ai_provider(provider="auto", gemini_api_key=None,
                           groq_api_key=None,
                           gemini_model="gemini-2.5-flash",
                           groq_model="llama-3.3-70b-versatile",
                           timeout=30):
    """Build an AI provider callable from configured keys, or return None.

    ``auto`` tries Gemini first and Groq second when both keys exist.  Keys
    are used only in request headers and are never logged or returned.
    """
    provider = (provider or "auto").lower()
    attempts = []
    if provider in ("auto", "gemini") and gemini_api_key:
        attempts.append(("gemini", gemini_api_key, gemini_model))
    if provider in ("auto", "groq") and groq_api_key:
        attempts.append(("groq", groq_api_key, groq_model))
    if provider == "groq" and groq_api_key:
        attempts = [("groq", groq_api_key, groq_model)]
    if provider == "gemini" and gemini_api_key:
        attempts = [("gemini", gemini_api_key, gemini_model)]
    if not attempts:
        return None

    def call(analysis, script, item, previous_metadata=None):
        prompt = _ai_prompt(analysis, script, item, previous_metadata)
        errors = []
        for name, api_key, model in attempts:
            try:
                if name == "gemini":
                    return _gemini_candidate(api_key, model, timeout, prompt)
                return _groq_candidate(api_key, model, timeout, prompt)
            except Exception as exc:  # provider failure -> try next/fallback
                errors.append(f"{name}: {exc.__class__.__name__}")
        raise SeoAiError("AI SEO providers failed (" + ", ".join(errors) + ").")

    return call


def generate_metadata(script, item=None, ai_provider=None,
                      previous_metadata=None):
    """Generate validated platform SEO metadata for one reel.

    ``ai_provider`` is a callable receiving
    ``(analysis, script, item, previous_metadata)`` and returning a candidate
    dict.  Any provider exception or invalid/unrelated candidate falls back
    to deterministic metadata derived from the actual content.
    """
    analysis = analyze_content(script, item)
    script_candidate = _candidate_from_script(script)
    candidate_used = bool(
        _filter_hashtags(script_candidate.get("hashtags"), analysis, 1)
        or _candidate_detail(script_candidate, analysis)
        or (
            script_candidate.get("title")
            and _starts_with_main(
                script_candidate["title"], analysis["main_keyword"]
            )
        )
    )
    fallback = _deterministic_metadata(
        script,
        item,
        analysis,
        previous=previous_metadata,
        candidate=script_candidate,
        source=(
            "script_ai_candidate+content_analysis"
            if candidate_used else "content_analysis"
        ),
    )
    if ai_provider is None:
        return fallback
    try:
        candidate = ai_provider(analysis, script, item, previous_metadata)
        metadata = _normalise_ai_candidate(
            candidate, script, item, analysis, previous=previous_metadata
        )
        if metadata is not None:
            return metadata
    except Exception:
        pass
    fallback["generation_source"] = "content_fallback_after_ai_failure"
    fallback["validation_problems"] = validate_metadata(
        fallback, script=script, item=item,
        previous_metadata=previous_metadata,
    )
    return fallback
