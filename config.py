"""Tech Shot — env-based configuration.

Every secret / credential comes from the environment (locally from a `.env`
file that is NEVER committed, in GitHub Actions from repository Secrets).
This module contains NO secret values — only names and non-sensitive defaults.

Secret names used by this project (exact names, as stored in GitHub Secrets):
    FACEBOOK_PAGE_ID
    INSTAGRAM_BUSINESS_ACCOUNT_ID
    FACEBOOK_PAGE_ACCESS_TOKEN   (long-lived Page token; also used for Instagram)
    META_APP_ID
    YOUTUBE_CHANNEL_ID
    YOUTUBE_CLIENT_ID
    YOUTUBE_CLIENT_SECRET
    YOUTUBE_REFRESH_TOKEN
    GEMINI_API_KEY       (optional; dynamic SEO metadata)
    GROQ_API_KEY         (optional; dynamic SEO metadata)
    APPRISE_URLS         (optional; failure alerts)
    HEALTHCHECKS_PING_URL (optional; cron monitoring)
"""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent

BRAND = "Tech Shot"
BRAND_TAGLINE = "Tech + AI ki khabrein, simple Hindi me"

# --- Content library -------------------------------------------------------
CONTENT_DIR = Path(os.environ.get("TECHSHOT_CONTENT_DIR", REPO_ROOT / "content"))

# --- Publishing (values come ONLY from the environment) --------------------
FACEBOOK_PAGE_ID = os.environ.get("FACEBOOK_PAGE_ID")
INSTAGRAM_BUSINESS_ACCOUNT_ID = os.environ.get("INSTAGRAM_BUSINESS_ACCOUNT_ID")
FACEBOOK_PAGE_ACCESS_TOKEN = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN")
META_APP_ID = os.environ.get("META_APP_ID")
YOUTUBE_CHANNEL_ID = os.environ.get("YOUTUBE_CHANNEL_ID")
YOUTUBE_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN")

# --- Dynamic SEO metadata ---------------------------------------------------
# Optional AI help for title/keywords/hashtags/tags.  Keys come only from the
# environment / GitHub Secrets.  With no key, or if the provider fails, the
# publish path uses the content-derived fallback in src/seo.py.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
SEO_AI_PROVIDER = os.environ.get("TECHSHOT_SEO_AI_PROVIDER", "auto")
GEMINI_SEO_MODEL = os.environ.get(
    "TECHSHOT_GEMINI_SEO_MODEL", "gemini-2.5-flash"
)
GROQ_SEO_MODEL = os.environ.get(
    "TECHSHOT_GROQ_SEO_MODEL", "llama-3.3-70b-versatile"
)
SEO_AI_TIMEOUT = float(os.environ.get("TECHSHOT_SEO_AI_TIMEOUT", "30"))

# Public HTTPS URL where a finished video is hosted (Instagram needs this —
# it cannot upload a file directly). E.g. a raw file URL in this repo.
# Set per publish run; never a secret.
VIDEO_PUBLIC_URL = os.environ.get("TECHSHOT_VIDEO_PUBLIC_URL")

# YouTube uploads stay PRIVATE by default: the Google Cloud project is not
# audited yet, so public uploads are not possible until verification.
# Set TECHSHOT_YOUTUBE_PRIVACY=public only after the project is audited.
YOUTUBE_PRIVACY = os.environ.get("TECHSHOT_YOUTUBE_PRIVACY", "private")

GRAPH_API_VERSION = "v21.0"
GRAPH_API_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"

# --- Voice ------------------------------------------------------------------
# PRIMARY voice: Kokoro-82M (hexgrad/kokoro) — open-weight, Apache-2.0, free.
# Runs in GitHub Actions and locally. Default voice hm_omega (male);
# hf_alpha (female) is on standby via KOKORO_VOICE_FEMALE.
# Speed 1.01x (Rahasya Bharat, since 2026-11-04): a touch slower than
# Kokoro's default 1.0 so Hindi lands a little more clearly.
# FALLBACK order: Kokoro -> edge-tts (free, no key) -> Piper (offline).
# Do NOT wire Google Neural2 or Azure here (paid; no Tech Shot
# credentials — those belong to the user's other project, not this one).
# Chatterbox / VoiceStudio are NOT used anywhere (test/idea level only).
TTS_ENGINE = os.environ.get("TECHSHOT_TTS_ENGINE", "kokoro")
KOKORO_REPO = os.environ.get(
    "TECHSHOT_KOKORO_REPO", "https://github.com/baba607/kokoro"
)
# Default is the user's fork (baba607/kokoro, fork in progress 2026-11-23).
# If the fork URL fails to clone, installers fall back to upstream
# https://github.com/hexgrad/kokoro — see .github/workflows/build.yml.
# Override with TECHSHOT_KOKORO_REPO if the fork moves.
KOKORO_MODEL = os.environ.get("TECHSHOT_KOKORO_MODEL", "hexgrad/Kokoro-82M")
KOKORO_VOICE = os.environ.get("TECHSHOT_KOKORO_VOICE", "hm_omega")
KOKORO_VOICE_FEMALE = os.environ.get(
    "TECHSHOT_VOICE_FEMALE", os.environ.get("VOICE_FEMALE", "hf_alpha")
)
KOKORO_LANG = os.environ.get("TECHSHOT_KOKORO_LANG", "h")  # 'h' = Hindi
KOKORO_SPEED = float(os.environ.get("TECHSHOT_KOKORO_SPEED", "1.0"))
# NOTE (2026-11-24): MUST stay 1.0. Passing an explicit speed != 1.0 to
# this kokoro fork breaks the audio: each chunk comes out loud in its
# first half and ~8dB too quiet in the second half (measured on the v3
# 1.01x and v4 0.95x builds — half the narration inaudible under the
# music, which is what the user heard as "speed jada hai + lambe pause").
# v1 (no speed argument at all) was full voice and Ajay approved it.
# kokoro_tts.py therefore omits the speed argument entirely when 1.0.
# Fallback voice: edge-tts (Microsoft neural, free, no key). Voice is the
# male Hindi neural voice; it only needs network at build time (CI has it).
EDGE_TTS_VOICE = os.environ.get("TECHSHOT_EDGE_TTS_VOICE", "hi-IN-MadhurNeural")
# Silence trim (stdlib, wave module): at most this much silence is kept at
# the ends of each voice chunk, and long internal pauses shrink toward it.
# 0.15 (29 Nov 2026): the 0.35 cap left up to ~0.9s of music-only dead air
# at every scene cut (kept trailing + TAIL + GAP_BEFORE + kept leading),
# which the user hears as the voice lagging behind the picture. The first
# word of the 29 Nov laptop reel started at ~0.47s for the same reason.
TRIM_MAX_SILENCE = float(os.environ.get("TECHSHOT_TRIM_MAX_SILENCE", "0.15"))
PIPER_MODEL = os.environ.get(
    "TECHSHOT_PIPER_MODEL",
    os.path.expanduser("~/workspace/tech-shot/voices/hi_IN-pratham-medium.onnx"),
)
# Python that has piper-tts installed (the demo venv). Defaults to current.
PIPER_PYTHON = os.environ.get("TECHSHOT_PIPER_PYTHON", "python3")
PIPER_LENGTH_SCALE = float(os.environ.get("TECHSHOT_PIPER_LENGTH_SCALE", "1.0"))

# --- Video ------------------------------------------------------------------
VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30

# --- Background music -------------------------------------------------------
# CC0 / public-domain tracks bundled in assets/music/ (see its README.md).
# One track per reel, picked by stable rotation on the reel id. Mixed at
# 0.25 under the voiceover, 2s fade-in, 4s fade-out, limiter 0.95.
MUSIC_ENABLED = os.environ.get("TECHSHOT_MUSIC_ENABLED", "1").lower() not in (
    "0", "false", "no", "off")
MUSIC_DIR = Path(os.environ.get("TECHSHOT_MUSIC_DIR",
                                REPO_ROOT / "assets" / "music"))
MUSIC_VOLUME = float(os.environ.get("TECHSHOT_MUSIC_VOLUME", "0.25"))
MUSIC_FADE_IN = float(os.environ.get("TECHSHOT_MUSIC_FADE_IN", "2.0"))
MUSIC_FADE_OUT = float(os.environ.get("TECHSHOT_MUSIC_FADE_OUT", "4.0"))
MUSIC_LIMIT = float(os.environ.get("TECHSHOT_MUSIC_LIMIT", "0.95"))

# --- Alerts / monitoring ------------------------------------------------------
# Optional.  With neither set, alerts are no-ops.  Values are secrets because
# Apprise URLs and Healthchecks ping URLs can contain tokens.
APPRISE_URLS = os.environ.get("APPRISE_URLS")
HEALTHCHECKS_PING_URL = os.environ.get("HEALTHCHECKS_PING_URL")

# Loudness normalization is opt-in until it has been listened to on real
# reels.  Set TECHSHOT_LOUDNESS_NORMALIZE=1 to normalize the voiceover with
# ffmpeg-normalize before the final encode.
LOUDNESS_NORMALIZE = os.environ.get(
    "TECHSHOT_LOUDNESS_NORMALIZE", "0"
).lower() in ("1", "true", "yes", "on")
LOUDNESS_TARGET = float(os.environ.get("TECHSHOT_LOUDNESS_TARGET", "-16"))

# --- News -------------------------------------------------------------------
SCAN_MIN_SCORE = float(os.environ.get("TECHSHOT_SCAN_MIN_SCORE", "6.0"))
SCAN_LIMIT = int(os.environ.get("TECHSHOT_SCAN_LIMIT", "10"))


def missing_secrets(*names):
    """Return the subset of the named secrets that are not set."""
    return [n for n in names if not os.environ.get(n)]


def require_secrets(*names):
    """Raise a clear error naming (not printing) any missing secret."""
    missing = missing_secrets(*names)
    if missing:
        raise RuntimeError(
            "Missing required secret(s): " + ", ".join(missing)
            + ". Set them as environment variables (locally) or GitHub Secrets."
        )
