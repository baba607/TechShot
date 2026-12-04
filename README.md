# Tech Shot — Hindi Tech + AI News Reels (free, automated, approval-first)

**Tech + AI ki khabrein, simple Hindi me.** 🚀
Instagram Reels · Facebook Reels · YouTube Shorts — target 3/day.

**Cost: ₹0/month by default.** No paid API or subscription is required.
Optional Gemini/Groq keys can help generate SEO metadata; without them, the
built-in content-derived SEO fallback runs automatically.

> **Approval mode first:** nothing ever publishes without a human watching
> the video and approving it. The pipeline only *prepares* reels — a human
> decides what goes live. Verification fail = **NO PUBLISH**, no exceptions.

## How it works

```
News (free RSS) → Score 0-10 → Verify (source + date + 2nd source for big stories)
  → Duplicate check → Hindi script (30-45s) → Images (Muse, scene-wise)
  → Voice (Kokoro, Piper fallback) → FFmpeg assemble (1080x1920, zoom/pan, subtitles)
  → Quality check → HUMAN APPROVAL → Dynamic SEO from actual content
  → Publish (platform-specific metadata)
```

Statuses: `DISCOVERED → VERIFIED → SCRIPT_READY → AUDIO_READY → VIDEO_READY
→ APPROVAL_PENDING → APPROVED → SCHEDULED → PUBLISHED / FAILED`

## Setup (local)

```bash
git clone https://github.com/baba607/TechShot.git
cd TechShot
pip install -r requirements.txt
# Voice (primary): Kokoro — see "Voice" below
# Voice (fallback): pip install piper-tts  (+ hi_IN-pratham-medium.onnx model)
cp .env.example .env   # if present; never commit .env
```

FFmpeg 8+ must be installed (`ffmpeg -version`). No other system deps locally.

## Secrets (GitHub → Settings → Secrets and variables → Actions)

Values live **only** in GitHub Secrets / your local `.env` — never in code.
The workflows reference these exact names:

| Secret | Used by | Notes |
|---|---|---|
| `FACEBOOK_PAGE_ID` | Facebook publish | Page "TechShot.Hindi" |
| `INSTAGRAM_BUSINESS_ACCOUNT_ID` | Instagram publish | IG business account id |
| `FACEBOOK_PAGE_ACCESS_TOKEN` | Facebook + Instagram | Long-lived Page token (never expires) |
| `META_APP_ID` | Reference | Meta developer app "Tech Shot" |
| `YOUTUBE_CHANNEL_ID` | YouTube publish | Channel "Tech Shot Hindi" |
| `YOUTUBE_CLIENT_ID` | YouTube publish | Desktop OAuth client |
| `YOUTUBE_CLIENT_SECRET` | YouTube publish | From Google Cloud console |
| `YOUTUBE_REFRESH_TOKEN` | YouTube publish | OAuth refresh token |
| `GEMINI_API_KEY` | Dynamic SEO (optional) | Gemini title/keywords/hashtags/tags help |
| `GROQ_API_KEY` | Dynamic SEO (optional) | Groq title/keywords/hashtags/tags help |

Also set (optional): `TECHSHOT_VIDEO_PUBLIC_URL` (public video URL — Instagram
needs it), `TECHSHOT_KOKORO_REPO` (defaults to the baba607/kokoro fork).

## Voice

- **Primary: Kokoro-82M** — open-weight, Apache-2.0, free, runs in GitHub
  Actions. Default voice **`hm_omega`** (male).
- **Standby: `hf_alpha`** (female) — set a script's `voice: female`, or
  `TECHSHOT_KOKORO_VOICE=hf_alpha`.
- **Fallback: Piper** (`hi_IN-pratham-medium`, offline) — used only if Kokoro
  fails. Nothing else is wired: no Google Neural2, no Azure (paid).
- Repo: `KOKORO_REPO` (default `https://github.com/baba607/kokoro`, the
  user's fork of `https://github.com/hexgrad/kokoro`). Installers try the
  fork first and fall back to upstream if the fork fails to clone.
- Both engines need **Devanagari** Hindi input — scripts carry
  `voiceover_devanagari` alongside the Roman Hindi voiceover.

## Dynamic SEO metadata

Immediately before publishing, `src/seo.py` analyses the reel's actual
content: item title/summary, hook, voiceover transcript and scene text. It
identifies the main keyword, related keywords and audience search terms, then
generates separate YouTube, Instagram and Facebook metadata. Titles and
descriptions/captions start with the main keyword. Hashtags and tags are
unique, content-relevant and never taken from a fixed set.

If `GEMINI_API_KEY` or `GROQ_API_KEY` is configured, that provider helps
generate the metadata and the result is validated against the content. If no
key is configured, the provider fails, or its output is unrelated/repetitive,
the deterministic content-derived fallback generates the metadata instead.
The final validation runs before any platform publish call.

## Run it

```bash
# 1. Daily scan: news -> verify -> draft scripts (no publishing)
python pipeline.py scan --limit 10

# 2. Finish the draft script (content/YYYY/MM/DD/<id>/script.md):
#    write the Roman + Devanagari voiceover and 5 scenes.  SEO captions,
#    hashtags and tags are generated automatically at publish time.
#    See content/examples/ for the finished format.

# 3. Build: voice -> video -> quality check (needs 5 scene images in the reel dir)
python pipeline.py build 20261123-gemini-4-neon

# 4. WATCH final_video.mp4, then approve or reject
python pipeline.py approve 20261123-gemini-4-neon
# python pipeline.py reject 20261123-gemini-4-neon --note "scene 3 image off"

# 5. Publish (only APPROVED reels, only with --approve)
python pipeline.py publish --id 20261123-gemini-4-neon --platform instagram --approve
python pipeline.py publish --id 20261123-gemini-4-neon --platform youtube --approve --dry-run

# Preview the dynamic SEO metadata for one reel (no publishing)
python pipeline.py seo 20261123-gemini-4-neon
python pipeline.py seo 20261123-gemini-4-neon --no-ai  # fallback only

# Library status
python pipeline.py status
python pipeline.py status 20261123-gemini-4-neon
```

## GitHub Actions

| Workflow | Trigger | Does |
|---|---|---|
| `daily-scan.yml` | Daily 10:00 IST + manual | Scan → verify → draft scripts → commit + tracking issue. **Never publishes.** |
| `build.yml` | Manual (`reel_id`) | Installs Kokoro (fork → upstream fallback) + Piper fallback, builds the reel, uploads the mp4 as an artifact for human review. **Never publishes.** |
| `publish.yml` | Manual (`reel_id`, `platforms`, `approve=yes`) | Publishes ONLY if `approve=yes` AND the reel is APPROVED. |

## YouTube caveats (known)

- The Cloud project is **not audited** yet → uploads stay **private**
  (`TECHSHOT_YOUTUBE_PRIVACY=private`, the default). Set it to `public`
  only after Google verification.
- **Testing-mode** refresh tokens expire in 7 days — re-authorize weekly
  until the OAuth app is in Production.

## Layout

```
pipeline.py            CLI (scan / build / approve / reject / publish / status)
config.py              Env-based config — secret NAMES only, no values
src/
  news.py              RSS discovery + scoring (Google News, Gadgets360, official blogs)
  verify.py            Verification rules (fail = NO PUBLISH)
  script.py            Hindi script template, validation, .md parser
  voice.py             Kokoro primary / Piper fallback TTS
  kokoro_tts.py        Kokoro runner (stdin Devanagari -> wav)
  video.py             FFmpeg assembly (zoompan, subtitles, 1080x1920)
  quality.py           ffprobe checks (playable, ratio, duration, audio, black frames)
  seo.py               Dynamic content-derived SEO + Gemini/Groq + fallback
  captions.py          Platform caption helpers backed by seo.py
  library.py           content/YYYY/MM/DD/<id>/ status tracking (JSON)
  publish/
    instagram.py       IG Graph API container flow (Reels)
    facebook.py        FB Page Reels via Graph API
    youtube.py         YouTube Data API v3 resumable upload
content/
  examples/            The 3 finished scripts (reel 01/02/03) as reference
  YYYY/MM/DD/<id>/     One folder per reel (item.json, script.md, final_video.mp4)
tests/                 Unit tests (mocked feeds, dry-run publish, real Piper fallback)
.github/workflows/     daily-scan.yml / build.yml / publish.yml
```

## Tests

```bash
python -m py_compile $(find . -name '*.py' -not -path './venv/*')
python -m unittest discover -s tests -v
```

## Rules that never bend

1. Unverified story → never publish, however viral.
2. No dates / prices / specs invented — only what the sources say.
3. No real shop data, no secrets in code, no credentials in chat.
4. A human watches every video before it goes live.


## Free tools integrated (2026-12-03)

- `python pipeline.py watch` — urlwatch page/price monitoring. Copy
  `watch/urls.yaml.example` to `watch/urls.yaml` and add pages.
- Apprise + Healthchecks — optional failure/cron alerts. Set GitHub Secrets
  `APPRISE_URLS` and/or `HEALTHCHECKS_PING_URL`; test with
  `python pipeline.py notify-test`.
- `python pipeline.py product <url>` — extruct + price-parser product
  price/spec extraction for evergreen research. Verify with a second source.
- `python pipeline.py ocr <image-or-pdf>` — optional PaddleOCR; install
  `requirements-ocr.txt` first.
- `python pipeline.py normalize <in> <out>` — ffmpeg-normalize loudness.
  Automatic voiceover normalization is opt-in with
  `TECHSHOT_LOUDNESS_NORMALIZE=1`.
- `python pipeline.py auto-trim <in> <out>` — manual auto-editor only. It is
  not wired into production voice trimming because it previously silenced
  Kokoro chunks; install `requirements-optional.txt` if needed.
- edge-tts remains the Hindi voice fallback: Kokoro -> edge-tts -> Piper.


## Variety research queue

`python pipeline.py research --save` builds `research/queue.json` from fresh
signals (including Hacker News) plus a broad evergreen seed bank.  Topics
similar to recent reels and over-used categories are penalised, and the first
picks are spread across categories so the same phone/laptop comparison does
not repeat.  Research is discovery only: verify every picked topic with two
independent sources before scripting.


## Hook + title packaging check

Idea adapted from Jakeschincariol/youtube-agent-skill (MIT, free, no API key):
score the hook before building and lint title + thumbnail as one pairing.

```bash
python pipeline.py hook "Smart TV kharidne se pehle 3 galtiyan mat karo"
python pipeline.py title-lint "Smart TV Kharidne Ki Galtiyan India" --thumb "3 Galtiyan"
```

Tech Shot keeps its own automation (research, build, SEO, publish); only the
free packaging checks were adopted.  Scores are heuristics, not predictions.
