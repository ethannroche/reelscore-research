"""Retrospective, same-account reference screening on one day of saved observations."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from math import isfinite
from statistics import median


@dataclass(frozen=True)
class Post:
    account: str
    post_id: str
    duration: float
    age: float
    views: int
    collected: str


def read_market(path, market):
    """Reject ambiguous input instead of silently accepting a duplicated metric."""
    required = {"account", "post_id", "platform", "niche", "views", "posted_at", "collected_at", "duration_s"}
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp, strict=True)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or not required.issubset(columns):
            raise ValueError("CSV missing required fields or contains duplicate columns")
        for row in reader:
            if None in row or any(row[field] is None for field in required):
                raise ValueError(f"CSV field mismatch at line {reader.line_num}")
            if f"{row['platform']}/{row['niche']}" == market:
                rows.append(row)
    return rows


def _time(value):
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamps must include a UTC offset")
    return dt.astimezone(timezone.utc)


def _read(row):
    account, key = row["account"].strip(), row["post_id"].strip()
    length, views = float(row["duration_s"]), int(row["views"])
    when = _time(row["collected_at"])
    age = (when - _time(row["posted_at"])).total_seconds() / 86400
    if not account or not key or not isfinite(length) or length <= 0 or views < 0 or age < 0:
        raise ValueError("invalid account, post ID, duration, views or chronology")
    return Post(account, key, length, age, views, when.date().isoformat())


def _score(post, peers, floor, multiple):
    peers.sort(key=lambda p: (p.views, p.post_id))
    counts = [p.views for p in peers]
    # Deleting a minimum maximizes the median. Deleting a maximum minimizes it.
    # These bound all possible one-peer omissions, including the case of ties.
    low, mid, high = median(counts[:-1]), median(counts), median(counts[1:])
    robust = low >= floor and post.views >= high * multiple
    return {
        "post_id": post.post_id,
        "account": post.account,
        "views": post.views,
        "duration_s": post.duration,
        "age_days": round(post.age, 3),
        "peer_count": len(peers),
        "peer_ids": [p.post_id for p in peers],
        "peer_median": mid,
        "median_range": [low, high],
        "multiple": post.views / mid if mid else None,
        "minimum_multiple": post.views / high if high else None,
        "decision": (
            "review"
            if robust
            else "small_base"
            if low < floor
            else "sensitive"
            if post.views >= mid * multiple
            else "below_threshold"
        ),
    }


def screen(rows, *, duration=16.0, tolerance=4.0, min_peers=5, floor=1000, multiple=2.0):
    """Match candidates to controls without conditioning on their views."""
    if not all(isfinite(x) for x in (duration, tolerance, multiple)) or not (
        0 <= tolerance < duration and min_peers >= 3 and floor >= 1 and multiple > 1
    ):
        raise ValueError("require 0 ≤ tolerance < duration, ≥3 peers, floor ≥1, multiple >1")
    if not rows:
        raise ValueError("no rows for this market")
    by_channel = defaultdict(list)
    ids, dates, markets = set(), set(), set()
    excluded = Counter()
    sparse = []
    for row in rows:
        try:
            p = _read(row)
            markets.add((row["platform"], row["niche"]))
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise ValueError(f"bad row for {row.get('post_id')!r}: {exc}") from exc
        if p.post_id in ids:
            raise ValueError(f"duplicate post_id {p.post_id!r}")
        ids.add(p.post_id)
        dates.add(p.collected)
        if not 7 <= p.age <= 365:
            excluded["outside_age"] += 1
            continue
        by_channel[p.account].append(p)
    if len(dates) != 1 or len(markets) != 1:
        raise ValueError("select a single market and a single UTC collection date")

    scored = []
    for group in by_channel.values():
        for post in group:
            if abs(post.duration - duration) > tolerance:
                excluded["outside_duration"] += 1
                continue
            peers = [
                c
                for c in group
                if c.post_id != post.post_id
                and post.age / 2 <= c.age <= post.age * 2
                and post.duration / 1.5 <= c.duration <= post.duration * 1.5
            ]
            if len(peers) < min_peers:
                excluded["sparse"] += 1
                sparse.append({"post_id": post.post_id, "peer_count": len(peers)})
                continue
            scored.append(_score(post, peers, floor, multiple))
    scored.sort(
        key=lambda r: (r["decision"] != "review", -(r["minimum_multiple"] or 0), -r["views"], r["post_id"])
    )
    decisions = Counter(r["decision"] for r in scored)
    review = [r for r in scored if r["decision"] == "review"]
    by_views = sorted(scored, key=lambda r: (-r["views"], r["post_id"]))
    k = min(10, len(review))
    comparison = {
        "full_median_passes": sum(
            r["peer_median"] >= floor and r["views"] >= multiple * r["peer_median"] for r in scored
        ),
        "omission_passes": len(review),
        "review_accounts": len({r["account"] for r in review}),
        "k": k,
        "raw_top_k_accounts": len({r["account"] for r in by_views[:k]}),
        "review_top_k_accounts": len({r["account"] for r in review[:k]}),
    }
    return {
        "schema_version": 1,
        "market": "/".join(markets.pop()),
        "snapshot_utc": dates.pop(),
        "criteria": {
            "duration": duration,
            "tolerance": tolerance,
            "min_peers": min_peers,
            "median_floor": floor,
            "multiple": multiple,
            "age_days": [7, 365],
            "peer_age_factor": 2,
            "peer_duration_factor": 1.5,
        },
        "observed": len(rows),
        "excluded": dict(sorted(excluded.items())),
        "matched": len(scored),
        "accounts": len({r["account"] for r in scored}),
        "decisions": dict(sorted(decisions.items())),
        "raw_leader": by_views[0]["post_id"] if scored else None,
        "comparison": comparison,
        "results": scored,
        "sparse": sorted(sparse, key=lambda r: r["post_id"]),
    }


def _pick(report):
    return [r for r in report["results"] if r["decision"] == "review"]


def render(report):
    picks = _pick(report)
    lines = [
        f"{report['market']} · {report['snapshot_utc']} UTC · historical references",
        f"{report['observed']} observations · {report['matched']} matched · {len(picks)} for review",
    ]
    for r in picks:
        lines.append(
            f"{r['account']}  {r['post_id']}  {r['duration_s']:g}s  "
            f"{r['views']:,} views  {r['minimum_multiple']:.2f}× minimum  "
            f"{r['peer_count']} peers"
        )
    return "\n".join(lines + ["Check topic and audience manually. No forecast or sales inference."])


def html(report):
    from urllib.parse import quote

    def label(row):
        key = row["post_id"]
        if report["market"].startswith("youtube_shorts/"):
            href = "https://www.youtube.com/watch?v=" + quote(key, safe="")
            return f'<a rel="noreferrer" href="{href}">{escape(key)}</a>'
        return escape(key)

    picks = _pick(report)
    settings = report["criteria"]
    title = escape(report["market"])
    comp = report["comparison"]
    parts = [
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="referrer" content="no-referrer"><title>Reference review | {title}</title>
    <style>
    body{{background:#f6f5f1;color:#172638;font:16px/1.55 system-ui;margin:0 auto;
    max-width:840px;padding:4vw 6vw;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}}
    header,article{{display:flex;justify-content:space-between;gap:1rem;flex-wrap:wrap;
    padding:1rem 0;border-bottom:1px solid #bbc6ca}}
    header{{border-bottom:2px solid}}h1{{font:normal clamp(2rem,6vw,4rem)/1.05 Georgia;
    margin:2rem 0 1rem;letter-spacing:-.03em}}b,a{{color:#006357}}small{{color:#43505b}}
    aside{{background:#e5ede9;padding:1rem}}summary{{cursor:pointer}}details{{margin-top:1rem}}
    </style><header><strong>REELSCORE / {title}</strong><span>{report["snapshot_utc"]} UTC</span></header>
    <main><h1>{len(picks)} clips to inspect</h1>
    <p>{report["observed"]:,} saved observations. {report["matched"]} matched clips from
    {report["accounts"]} accounts. Screened for {settings["duration"]:g} ± {settings["tolerance"]:g} seconds.</p>
    <aside>Open each source and check the subject, audience and delivery. A high view count cannot
    tell us which edit worked, or how many viewers became customers.</aside>"""
    ]
    parts.append(f"""<p>{comp["full_median_passes"]} clips cleared the full median screen.
    {comp["omission_passes"]} still cleared it after every single omission.</p>""")
    if comp["k"]:
        parts.append(f"""<p>For the first {comp["k"]} choices, sorting matched clips by views
        covers {comp["raw_top_k_accounts"]} accounts. The review list covers
        {comp["review_top_k_accounts"]}.</p>""")
    for r in picks:
        lo, hi = r["median_range"]
        parts.append(f"""<article><div><strong>{escape(r["account"])}</strong> &nbsp; {label(r)}
        <br>{r["duration_s"]:g}s · {r["views"]:,} views · {r["peer_count"]} peers
        <br><small>Peer median {r["peer_median"]:,} · {lo:,} to {hi:,} after one omission</small></div>
        <b>{r["minimum_multiple"]:.2f}× minimum</b></article>""")
    if report["raw_leader"]:
        leader = next(r for r in report["results"] if r["post_id"] == report["raw_leader"])
        status = "included" if leader["decision"] == "review" else "excluded"
        parts.append(
            f"<p>Most viewed matched clip · {label(leader)} · {leader['views']:,} views · {status}.</p>"
        )
    parts.append(f"""<details><summary>How the screen works</summary>
    <p>Use clips aged 7 to 365 days. Compare against at least {settings["min_peers"]} other
    clips on the same account, within a factor of two in age and 1.5 in duration.
    Keep a clip only if every one-peer omission still leaves at least
    {settings["multiple"]:g}× the median and the median stays at or above
    {settings["median_floor"]:,} views. This is a sensitivity check. It provides no probability of success.</p>
    </details></main></html>""")
    return "".join(parts)
