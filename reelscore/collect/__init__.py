"""Collect dated posts through optional API adapters. Tests inject synthetic responses."""
from __future__ import annotations

import csv
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

FIELDS = [
    "posted_at", "platform", "niche", "account", "post_id", "url", "duration_s", "caption",
    "followers", "views", "likes", "comments",
    # owner-only (own account or a customer who connected theirs); blank for public rows
    "reach", "saves", "shares", "avg_watch_s", "skip_rate",
    "collected_at", "source",
]


def http_get(url: str, params: dict) -> dict:
    full = f"{url}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(full, timeout=30) as r:  # noqa: S310 (fixed https hosts)
        return json.loads(r.read())


def http_post(url: str, params: dict, body: dict, token: str) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed https host)
        return json.loads(r.read())


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def merge(path: Path, rows: list[dict]) -> int:
    """Upsert rows keyed by (platform, niche, post_id); the newest collection wins.

    A channel found under two niches keeps its posts in both.
    """
    existing: dict[tuple[str, str, str], dict] = {}
    if path.exists():
        for r in csv.DictReader(path.open(newline="")):
            existing[(r["platform"], r.get("niche", ""), r["post_id"])] = r
    for r in rows:
        key = (r["platform"], r.get("niche") or "", str(r["post_id"]))
        old = existing.get(key)
        if old is None or old.get("collected_at", "") <= r.get("collected_at", ""):
            existing[key] = {**(old or {}), **{k: v for k, v in r.items() if v not in (None, "")}}
    out = sorted(existing.values(), key=lambda r: (r["platform"], r.get("posted_at", "")))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in out:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    return len(rows)
