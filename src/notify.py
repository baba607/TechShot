"""Tech Shot alerts: Apprise notifications + Healthchecks pings.

Both are optional and fail-safe.  Configure APPRISE_URLS and/or
HEALTHCHECKS_PING_URL in the environment / GitHub Secrets.  With neither
set, every function is a no-op and the pipeline behaves exactly as before.
Alert delivery must never fail a scan, build, or publish.
"""

import os
import urllib.request


def _apprise_urls():
    raw = os.environ.get("APPRISE_URLS", "")
    return [u.strip() for u in raw.replace("\n", ",").split(",") if u.strip()]


def notify(title, body):
    """Send an Apprise notification. Returns True only if delivered."""
    urls = _apprise_urls()
    if not urls:
        return False
    try:
        import apprise
        client = apprise.Apprise()
        for url in urls:
            client.add(url)
        return bool(client.notify(title=title, body=body))
    except Exception as exc:
        print(f"[notify] WARNING: Apprise alert failed ({exc})")
        return False


def healthcheck(status="success", body=""):
    """Ping Healthchecks: success, start, or fail. No-op if unconfigured."""
    base = os.environ.get("HEALTHCHECKS_PING_URL", "").rstrip("/")
    if not base:
        return False
    suffix = {"success": "", "start": "/start", "fail": "/fail"}.get(status)
    if suffix is None:
        raise ValueError("status must be success, start, or fail")
    try:
        req = urllib.request.Request(
            base + suffix,
            data=(body or "").encode("utf-8"),
            method="POST",
            headers={"User-Agent": "TechShot pipeline"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except Exception as exc:
        print(f"[notify] WARNING: Healthchecks ping failed ({exc})")
        return False


def report(event, ok=True, detail=""):
    """Report one pipeline event to Healthchecks and, on failure, Apprise."""
    healthcheck("success" if ok else "fail", f"{event}: {detail}")
    if not ok:
        notify(f"Tech Shot {event} failed", detail or event)
