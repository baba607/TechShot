#!/usr/bin/env python3
"""Tech Shot — pipeline CLI.

    python pipeline.py scan [--limit N] [--min-score S] [--dry-run]
    python pipeline.py build <reel-id> [--skip-tts] [--dry-run]
    python pipeline.py approve <reel-id>
    python pipeline.py reject <reel-id> [--note TEXT]
    python pipeline.py publish --id <reel-id> --platform instagram|facebook|youtube [--approve] [--dry-run]
    python pipeline.py seo <reel-id> [--save] [--no-ai]
    python pipeline.py research [--limit N] [--save]
    python pipeline.py hook "<hook line>"
    python pipeline.py title-lint "<title>" [--thumb "<thumbnail text>"]
    python pipeline.py watch [--urls watch/urls.yaml]
    python pipeline.py product <url>
    python pipeline.py ocr <image-or-pdf>
    python pipeline.py notify-test
    python pipeline.py normalize <input> <output>
    python pipeline.py auto-trim <input> <output>   # manual only
    python pipeline.py status [reel-id]
    python pipeline.py next       # oldest APPROVED reel id (scheduled publish)
    python pipeline.py ready      # SCRIPT_READY reel ids, oldest first

APPROVAL MODE (the whole point): nothing publishes without a human.
`publish` refuses unless BOTH hold: the reel's status is APPROVED (set by
`approve`, only after a human watched the video) AND the --approve flag is
passed. The GitHub publish workflow enforces the same rule server-side.

2026-11-24 — the user changed the rule: "no more approvals — build and
post directly". Muse therefore builds the reels each morning (scene
images made by Muse, build via the manual build.yml workflow) and
approves them, so the scheduled publish runs have APPROVED reels to
pick. `publish` still requires APPROVED status + --approve.

Before every publish, dynamic SEO metadata is generated from the reel's
actual content (see src/seo.py).  Gemini/Groq are used when their API keys
are configured; otherwise, and on any AI failure, the content-derived
fallback runs automatically.  No fixed hashtag/tag set is used.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from src import library, news, notify, ocr as ocr_mod, product as product_mod
from src import packaging, quality, research as research_mod, seo
from src import script as script_mod
from src import tools as tools_mod, verify
from src import video as video_mod
from src import voice as voice_mod
from src.publish import facebook, instagram, youtube

PLATFORMS = ("instagram", "facebook", "youtube")


def cmd_scan(args):
    notify.healthcheck("start", "scan")
    items = news.discover(limit=args.limit, min_score=args.min_score)
    print(f"[scan] {len(items)} candidate(s) above score {args.min_score}")
    made = 0
    for item in items:
        dup = library.find_duplicate(config.CONTENT_DIR, item["link"])
        if dup:
            print(f"[scan] skip (already in library as {dup}): {item['title'][:60]}")
            continue
        if args.dry_run:
            print(f"[scan:dry-run] would create: {item['title'][:80]} "
                  f"(score {item['score']})")
            continue
        data = library.create_item(
            config.CONTENT_DIR, item["title"],
            sources=[{"url": item["link"], "name": item["source"],
                      "date": item["published"].isoformat() if item["published"] else ""}],
            score=item["score"], summary=item.get("summary", ""))
        verdict, reasons = verify.verify({**item, "sources": data["sources"]})
        print(f"[scan] {data['id']} — score {item['score']} — {verdict}: "
              + "; ".join(reasons))
        if verdict == "VERIFIED":
            library.set_status(config.CONTENT_DIR, data["id"], "VERIFIED",
                               "; ".join(reasons))
            draft = script_mod.draft_from_item(item)
            d = library.item_dir(config.CONTENT_DIR, data["id"])
            (d / "script.md").write_text(script_mod.render_markdown(draft),
                                         encoding="utf-8")
            library.set_status(config.CONTENT_DIR, data["id"], "SCRIPT_READY",
                               "Draft script written — human to finish the voiceover.")
            print(f"[scan] draft script -> {d / 'script.md'}")
        else:
            data = library.load_item(config.CONTENT_DIR, data["id"])
            data["verification"] = {"verdict": verdict, "reasons": reasons}
            library.save_item(config.CONTENT_DIR, data)
            print(f"[scan] left DISCOVERED — needs a 2nd source / date before a script.")
        made += 1
    print(f"[scan] done: {made} new item(s).")
    notify.report("scan", True, f"{made} new item(s)")
    return 0


def _load_script(item_dir):
    md = item_dir / "script.md"
    if not md.exists():
        raise FileNotFoundError(f"No script.md in {item_dir} — write the "
                                "voiceover first (see content/examples/).")
    return script_mod.from_markdown(md.read_text(encoding="utf-8"))


def _seo_ai_provider(use_ai=True):
    if not use_ai:
        return None
    return seo.configured_ai_provider(
        provider=config.SEO_AI_PROVIDER,
        gemini_api_key=config.GEMINI_API_KEY,
        groq_api_key=config.GROQ_API_KEY,
        gemini_model=config.GEMINI_SEO_MODEL,
        groq_model=config.GROQ_SEO_MODEL,
        timeout=config.SEO_AI_TIMEOUT,
    )


def _previous_seo_metadata(current_reel_id):
    """Most recent published reel's SEO metadata, for repetition checks."""
    for item in library.list_items(config.CONTENT_DIR, status="PUBLISHED"):
        if item.get("id") == current_reel_id:
            continue
        metadata = item.get("seo_metadata")
        if isinstance(metadata, dict) and metadata:
            return metadata
    return None


def _generate_seo_metadata(data, script, use_ai=True):
    return seo.generate_metadata(
        script,
        item=data,
        ai_provider=_seo_ai_provider(use_ai=use_ai),
        previous_metadata=_previous_seo_metadata(data["id"]),
    )


def cmd_seo(args):
    data = library.load_item(config.CONTENT_DIR, args.reel_id)
    d = library.item_dir(config.CONTENT_DIR, args.reel_id)
    script = _load_script(d)
    metadata = _generate_seo_metadata(data, script, use_ai=not args.no_ai)
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    if metadata["validation_problems"]:
        print("[seo] validation FAILED:", file=sys.stderr)
        for problem in metadata["validation_problems"]:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    if args.save:
        data["seo_metadata"] = {
            **metadata,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        library.save_item(config.CONTENT_DIR, data)
        print(f"[seo] saved metadata for {args.reel_id}", file=sys.stderr)
    return 0


def cmd_build(args):
    data = library.load_item(config.CONTENT_DIR, args.reel_id)
    if data["status"] not in ("SCRIPT_READY", "AUDIO_READY"):
        print(f"[build] reel {args.reel_id} is {data['status']} — need SCRIPT_READY.")
        return 1
    d = library.item_dir(config.CONTENT_DIR, args.reel_id)
    script = _load_script(d)
    problems = script_mod.validate(script)
    if problems:
        print("[build] script invalid:")
        for p in problems:
            print("  -", p)
        return 1
    work = d / "work"
    work.mkdir(exist_ok=True)
    # 1. Voice (Kokoro primary, Piper fallback) — skip if wav chunks exist.
    if args.skip_tts:
        chunks = []
        for wav in sorted(work.glob("chunk_*.wav")):
            parts = wav.stem.replace("chunk_", "").split("c")
            scene_idx = int(parts[0][1:]) if parts[0].startswith("s") else 0
            chunks.append((wav.stem, wav, video_mod.wav_dur(wav), scene_idx))
        if not chunks:
            print("[build] --skip-tts but no chunk_*.wav in work/ — run without it.")
            return 1
    else:
        if args.dry_run:
            print("[build:dry-run] would TTS voiceover "
                  f"({script.get('voice', 'male')}) and assemble video.")
            return 0
        chunks = voice_mod.synthesize_chunks(script, work)
        library.set_status(config.CONTENT_DIR, args.reel_id, "AUDIO_READY",
                           "Voiceover done.")
    # 2. Images: 5 scene images must exist (made by Muse from the script).
    images = []
    for i in range(1, 6):
        found = sorted(d.glob(f"scene_{i}.*"))
        found = [f for f in found if f.suffix.lower() in (".webp", ".png", ".jpg")]
        if not found:
            print(f"[build] missing scene_{i} image in {d} — generate the scene "
                  "images first (Muse, from the script's scene table).")
            return 1
        images.append(found[0])
    # 3. Assemble + quality check.
    scene_texts = [s.get("text", "").replace(" ", "\\N", 1)
                   if "\\N" not in s.get("text", "") else s["text"]
                   for s in script["scenes"]]
    out = d / "final_video.mp4"
    _path, info = video_mod.build_reel(images, chunks, scene_texts, out, work,
                                       reel_id=args.reel_id)
    ok, report = quality.check_video(out)
    for name, c in report["checks"].items():
        print(f"[quality] {'PASS' if c['ok'] else 'FAIL'} {name}: {c['detail']}")
    if not ok:
        library.set_status(config.CONTENT_DIR, args.reel_id, "FAILED",
                           "Quality check failed.")
        print("[build] quality FAILED — video NOT sent for approval.")
        notify.report("build", False, f"{args.reel_id} quality check failed")
        return 1
    if data["status"] != "VIDEO_READY":
        library.set_status(config.CONTENT_DIR, args.reel_id, "VIDEO_READY",
                           f"Video ready ({info['total']}s).")
    library.set_status(config.CONTENT_DIR, args.reel_id, "APPROVAL_PENDING",
                       "Watch final_video.mp4, then approve/reject.")
    print(f"[build] done — {out} ({info['total']}s). Awaiting human approval.")
    notify.report("build", True, f"{args.reel_id} built ({info['total']}s)")
    return 0


def cmd_approve(args):
    data = library.load_item(config.CONTENT_DIR, args.reel_id)
    if data["status"] != "APPROVAL_PENDING":
        print(f"[approve] reel {args.reel_id} is {data['status']} — only "
              "APPROVAL_PENDING can be approved (watch the video first).")
        return 1
    library.set_status(config.CONTENT_DIR, args.reel_id, "APPROVED",
                       "Human approved after watching.")
    print(f"[approve] {args.reel_id} APPROVED — publishable.")
    return 0


def cmd_reject(args):
    data = library.load_item(config.CONTENT_DIR, args.reel_id)
    if data["status"] != "APPROVAL_PENDING":
        print(f"[reject] reel {args.reel_id} is {data['status']} — only "
              "APPROVAL_PENDING can be rejected.")
        return 1
    library.set_status(config.CONTENT_DIR, args.reel_id, "SCRIPT_READY",
                       args.note or "Rejected — rework the script/video.")
    print(f"[reject] {args.reel_id} sent back to SCRIPT_READY.")
    return 0


def cmd_publish(args):
    if not args.approve:
        print("[publish] REFUSED — approval mode: pass --approve only after "
              "a human watched the video and ran `pipeline.py approve`.")
        return 1
    data = library.load_item(config.CONTENT_DIR, args.reel_id)
    if data["status"] not in ("APPROVED", "PUBLISHED", "SCHEDULED"):
        print(f"[publish] REFUSED — reel {args.reel_id} is {data['status']}; "
              "run `pipeline.py approve` first.")
        return 1
    d = library.item_dir(config.CONTENT_DIR, args.reel_id)
    video_path = d / "final_video.mp4"
    if not video_path.exists():
        print(f"[publish] no final_video.mp4 in {d} — run build first.")
        return 1
    script = _load_script(d)
    # Dynamic SEO: analyse this reel's actual content immediately before
    # publishing.  Gemini/Groq run when configured; any AI failure falls
    # back to content-derived metadata inside seo.generate_metadata().
    metadata = _generate_seo_metadata(data, script, use_ai=True)
    if metadata["validation_problems"]:
        print("[publish] REFUSED — SEO final check failed:")
        for problem in metadata["validation_problems"]:
            print(f"  - {problem}")
        return 1
    print(f"[seo] main keyword: {metadata['main_keyword']} "
          f"({metadata['generation_source']})")
    print(f"[seo] YouTube title: {metadata['youtube']['title']}")
    if not args.dry_run:
        data["seo_metadata"] = {
            **metadata,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        library.save_item(config.CONTENT_DIR, data)
    results = {}
    for platform in args.platform:
        if platform == "instagram":
            url = args.video_url or config.VIDEO_PUBLIC_URL
            res = instagram.publish(
                url, metadata["instagram"]["caption"], dry_run=args.dry_run
            )
        elif platform == "facebook":
            res = facebook.publish(
                video_path, metadata["facebook"]["description"],
                dry_run=args.dry_run,
            )
        else:
            res = youtube.publish(
                video_path,
                metadata["youtube"]["title"],
                metadata["youtube"]["description"],
                metadata["youtube"]["tags"],
                dry_run=args.dry_run,
            )
        results[platform] = res
        print(f"[publish] {platform}: {'OK' if res['ok'] else 'FAILED'} — "
              f"{res['detail']}")
    if args.dry_run:
        print("[publish] dry run — nothing published, status unchanged.")
        return 0 if all(r["ok"] for r in results.values()) else 1
    data = library.load_item(config.CONTENT_DIR, args.reel_id)
    data.setdefault("publish", {}).update(results)
    library.save_item(config.CONTENT_DIR, data)
    if all(r["ok"] for r in results.values()):
        if data["status"] != "PUBLISHED":
            library.set_status(config.CONTENT_DIR, args.reel_id, "PUBLISHED",
                               "Published to: " + ", ".join(results))
        print(f"[publish] {args.reel_id} PUBLISHED.")
        notify.report("publish", True, f"{args.reel_id} published")
        return 0
    library.set_status(config.CONTENT_DIR, args.reel_id, "FAILED",
                       "Publish failed on: " +
                       ", ".join(p for p, r in results.items() if not r["ok"]))
    print("[publish] FAILED on some platform(s) — see above.")
    notify.report("publish", False, f"{args.reel_id} publish failed")
    return 1


def cmd_research(args):
    queue = research_mod.build_queue(config.CONTENT_DIR, limit=args.limit)
    for i, item in enumerate(queue, 1):
        print(f"{i}. [{item['category']}] {item['title']} "
              f"(score {item['score']}, {item['kind']}, {item['source']})")
        if item.get("url"):
            print(f"   {item['url']}")
    if args.save:
        path = research_mod.save_queue(queue, Path("research/queue.json"))
        print(f"[research] saved {path}")
    return 0


def cmd_hook(args):
    result = packaging.score_hook(args.hook)
    print(f"Hook score {result['score']}/100 ({result['verdict']}) {result['parts']}")
    for fix in result["fixes"]:
        print(f"- {fix}")
    return 0 if result["score"] >= 50 else 1


def cmd_title_lint(args):
    result = packaging.lint_title(args.title, args.thumb or "")
    if result["ok"]:
        print("Title/thumbnail pairing ok")
        return 0
    for problem in result["problems"]:
        print(f"- {problem}")
    return 1


def cmd_watch(args):
    return tools_mod.run_urlwatch(args.urls, args.cache, args.config)


def cmd_product(args):
    print(json.dumps(product_mod.fetch_product(args.url), ensure_ascii=False, indent=2))
    return 0


def cmd_ocr(args):
    try:
        lines = ocr_mod.ocr_image(args.path, lang=args.lang)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"[ocr] {exc}")
        return 1
    for line in lines:
        print(line)
    return 0


def cmd_notify_test(args):
    sent = notify.notify("Tech Shot test alert", "Apprise is configured.")
    pinged = notify.healthcheck("success", "notify-test")
    print(f"[notify] apprise={'sent' if sent else 'not configured/failed'} "
          f"healthchecks={'pinged' if pinged else 'not configured/failed'}")
    return 0


def cmd_normalize(args):
    ok = tools_mod.normalize_audio(args.input, args.output, args.target)
    print("[normalize] done" if ok else "[normalize] failed — original kept")
    return 0 if ok else 1


def cmd_auto_trim(args):
    print("[auto-trim] manual tool only — production trim stays stdlib.")
    return tools_mod.run_auto_editor(args.input, args.output)


def cmd_next(args):
    """Print the OLDEST APPROVED reel id (one line, machine-readable).

    Used by the scheduled publish workflow to pick the next reel for the
    09:00 / 14:00 / 19:00 IST slots. Exit 1 (message on stderr, stdout
    stays clean) when no reel is APPROVED.
    """
    items = library.list_items(config.CONTENT_DIR, status="APPROVED")
    if not items:
        print("no APPROVED reel — nothing to publish", file=sys.stderr)
        return 1
    oldest = min(items, key=lambda d: d.get("created_at", ""))
    print(oldest["id"])
    return 0


def cmd_ready(args):
    """Print SCRIPT_READY reel ids, one per line, oldest first.

    Used by Muse's morning build loop (oldest first, up to 3 reels a
    day). Exit 0 with no output when there is nothing ready. (A raw scan
    draft is SCRIPT_READY too but its voiceover is still a TODO — `build`
    rejects it at validation, fast, and the morning loop simply moves on
    to the next id.)
    """
    items = library.list_items(config.CONTENT_DIR, status="SCRIPT_READY")
    for item in reversed(items):  # list_items is newest-first
        print(item["id"])
    return 0


def cmd_status(args):
    if args.reel_id:
        data = library.load_item(config.CONTENT_DIR, args.reel_id)
        print(f"{data['id']} — {data['title']}")
        print(f"  status: {data['status']}  score: {data.get('score')}")
        for h in data.get("history", []):
            print(f"  {h['at'][:19]}  {h.get('from')} -> {h['to']}  {h.get('note', '')}")
        if data.get("publish"):
            for p, r in data["publish"].items():
                print(f"  publish {p}: {'OK' if r.get('ok') else 'FAILED'} — {r.get('detail')}")
    else:
        items = library.list_items(config.CONTENT_DIR)
        if not items:
            print("Library empty — run `pipeline.py scan` first.")
            return 0
        print(f"{'REEL':<28} {'STATUS':<16} SCORE  TITLE")
        for it in items[:30]:
            print(f"{it['id']:<28} {it['status']:<16} {str(it.get('score')):<6} "
                  f"{it['title'][:60]}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pipeline.py",
                                 description="Tech Shot — Hindi news Reels pipeline")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="Discover news, verify, write draft scripts")
    p.add_argument("--limit", type=int, default=config.SCAN_LIMIT)
    p.add_argument("--min-score", type=float, default=config.SCAN_MIN_SCORE)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("build", help="Script -> voiceover -> video -> quality")
    p.add_argument("reel_id")
    p.add_argument("--skip-tts", action="store_true",
                   help="Reuse existing chunk_*.wav in work/")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("approve", help="Human approves a reel for publishing")
    p.add_argument("reel_id")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("reject", help="Send a reel back for rework")
    p.add_argument("reel_id")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_reject)

    p = sub.add_parser("publish", help="Publish an APPROVED reel (needs --approve)")
    p.add_argument("--id", dest="reel_id", required=True)
    p.add_argument("--platform", nargs="+", choices=PLATFORMS, required=True)
    p.add_argument("--approve", action="store_true",
                   help="Explicit human approval for THIS publish run")
    p.add_argument("--video-url", default="",
                   help="Public video URL (Instagram only)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser(
        "seo", help="Preview dynamic SEO metadata generated from reel content"
    )
    p.add_argument("reel_id")
    p.add_argument("--save", action="store_true",
                   help="Save generated metadata into item.json")
    p.add_argument("--no-ai", action="store_true",
                   help="Use only the content-derived fallback")
    p.set_defaults(func=cmd_seo)

    p = sub.add_parser("research", help="Build a varied topic research queue")
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--save", action="store_true",
                   help="Save queue to research/queue.json")
    p.set_defaults(func=cmd_research)

    p = sub.add_parser("hook", help="Score a reel hook line")
    p.add_argument("hook")
    p.set_defaults(func=cmd_hook)

    p = sub.add_parser("title-lint", help="Lint title + thumbnail pairing")
    p.add_argument("title")
    p.add_argument("--thumb", default="")
    p.set_defaults(func=cmd_title_lint)

    p = sub.add_parser("watch", help="Monitor pages with urlwatch")
    p.add_argument("--urls", default="watch/urls.yaml")
    p.add_argument("--cache", default="watch/cache.db")
    p.add_argument("--config", default=None)
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("product", help="Extract product price/spec structured data")
    p.add_argument("url")
    p.set_defaults(func=cmd_product)

    p = sub.add_parser("ocr", help="OCR a screenshot/PDF with optional PaddleOCR")
    p.add_argument("path")
    p.add_argument("--lang", default="en")
    p.set_defaults(func=cmd_ocr)

    p = sub.add_parser("notify-test", help="Test Apprise + Healthchecks alerts")
    p.set_defaults(func=cmd_notify_test)

    p = sub.add_parser("normalize", help="Normalize audio loudness")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--target", type=float, default=config.LOUDNESS_TARGET)
    p.set_defaults(func=cmd_normalize)

    p = sub.add_parser("auto-trim", help="Manual auto-editor trim (not production)")
    p.add_argument("input")
    p.add_argument("output")
    p.set_defaults(func=cmd_auto_trim)

    p = sub.add_parser("status", help="Show library / one reel")
    p.add_argument("reel_id", nargs="?")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("next", help="Oldest APPROVED reel id (scheduled publish)")
    p.set_defaults(func=cmd_next)

    p = sub.add_parser("ready", help="SCRIPT_READY reel ids, oldest first")
    p.set_defaults(func=cmd_ready)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
