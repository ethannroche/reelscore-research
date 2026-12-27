"""Prospective finance comparisons. No outcomes are required at enrollment."""

from __future__ import annotations

import hashlib
import json
from .momentum import unique_fields
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from .momentum import EARLY, LATER, _read, _validate, freeze

FIRST = (
    "video_id",
    "channel_id",
    "topic",
    "published_utc",
    "duration_ms",
    "day0",
    "at0",
    "day1",
    "at1",
    "day2",
    "at2",
)
FINAL = ("video_id", "day19", "at19")
LIMIT = 10**19 - 1
PROTOCOL = "finance-youtube-6h-v1"


def _instant(s: str) -> datetime:
    if not isinstance(s, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", s
    ):
        raise ValueError("Use UTC times such as 2026-01-01T06:00:00Z")
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def _at(published, at, day):
    if abs(_instant(at) - published - timedelta(hours=6 + 24 * day)) > timedelta(
        minutes=30
    ):
        raise ValueError(f"Outside fixed day {day} window")


def enroll(rows: list[dict]) -> dict:
    """Use a single UTC publication date per channel and one contemporaneous wave."""
    if (
        not isinstance(rows, list)
        or not rows
        or not all(isinstance(r, dict) for r in rows)
    ):
        raise ValueError("Expected an early enrollment table")
    _validate(rows, FIRST)
    dates = defaultdict(set)
    starts = []
    for r in rows:
        if r["topic"] != "finance":
            raise ValueError("Require finance classification at enrollment")
        for key in ("video_id", "channel_id"):
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", r[key]):
                raise ValueError(f"Use a stable YouTube ID for {key}")
        if (
            not re.fullmatch(r"[0-9]{5}", r["duration_ms"])
            or not 12000 <= int(r["duration_ms"]) <= 20000
        ):
            raise ValueError("Duration must be between 12000 and 20000 milliseconds")
        start = _instant(r["published_utc"])
        dates[r["channel_id"]].add(start.date())
        if start > datetime.max - timedelta(hours=462, minutes=30):
            raise ValueError("No representable day 19 observation")
        starts.append(start)
        for day in (0, 1, 2):
            _at(start, r[f"at{day}"], day)
    if any(len(d) != 1 for d in dates.values()):
        raise ValueError("One publication date per channel")
    if max(_instant(r["at2"]) for r in rows) >= min(starts) + timedelta(
        hours=461, minutes=30
    ):
        raise ValueError("Close enrollment before the earliest day 19 measurement")
    base = freeze([{k: r[k] for k in EARLY} for r in rows])
    return {
        "protocol": PROTOCOL,
        "rows": sorted(rows, key=lambda r: r["video_id"]),
        "excluded_sparse": base["excluded_sparse"],
        "groups": base["groups"],
    }


def pair_bounds(ranges, a, b):
    """Attainable recent minus total hit extremes with inclusive ties.

    For a +1, maximize a and minimize every rival. For -1 do the converse.
    When neither extreme is possible, determine if the winner is forced.
    """
    if a == b:
        return 0, 0

    def wins(i, j):
        hi = ranges[i][1]
        return hi > ranges[j][0] and all(hi >= lo for lo, _ in ranges.values())

    def forced(i, j):
        lo = ranges[i][0]
        return lo > ranges[j][1] and all(
            lo >= v[1] for k, v in ranges.items() if k != i
        )

    return (
        -1 if wins(b, a) else int(forced(a, b)),
        1 if wins(a, b) else -int(forced(b, a)),
    )


def summarize(groups, totals):
    """Bound the paired comparison without imputing a missing measurement."""
    low = high = complete = same_pick = unresolved = absent = declines = 0
    for group in groups:
        ranges = {}
        known = True
        for row in group["candidates"]:
            vid, n = row["video_id"], int(row["day2"])
            if vid not in totals:
                absent += 1
                known = False
                ranges[vid] = (-n, LIMIT - n)
            else:
                gain = totals[vid] - n
                declines += gain < 0
                ranges[vid] = (gain, gain)
        a, b = (group["picks"][rule] for rule in ("recent_gain", "total_views"))
        lo, hi = pair_bounds(ranges, a, b)
        low += lo
        high += hi
        unresolved += lo != hi
        complete += known
        same_pick += a == b
    n = len(groups)
    if not n:
        raise ValueError("No eligible groups")
    return {
        "channels": n,
        "complete_channels": complete,
        "missing_videos": absent,
        "identical_picks": same_pick,
        "unresolved_channels": unresolved,
        "count_declines": declines,
        "paired_net_hits": [low, high],
        "paired_bounds_pp": [round(100 * x / n, 5) for x in (low, high)],
    }


def assess(plan: dict, outcomes: list[dict]) -> dict:
    if not isinstance(plan, dict) or plan.get("protocol") != PROTOCOL:
        raise ValueError("Unknown finance plan")
    rebuilt = enroll(plan.get("rows"))
    if json.dumps(plan, sort_keys=True) != json.dumps(rebuilt, sort_keys=True):
        raise ValueError("Decisions do not match the early inputs")
    _validate(outcomes, FINAL)
    by_id = {r["video_id"]: r for r in plan["rows"]}
    totals = {}
    for r in outcomes:
        video = r["video_id"]
        if video not in by_id:
            raise ValueError("Unknown day 19 ID")
        _at(_instant(by_id[video]["published_utc"]), r["at19"], 19)
        totals[video] = int(r["day19"])
    report = summarize(plan["groups"], totals)
    n = report["channels"]
    lower = report["paired_net_hits"][0] / n - math.sqrt(2 * math.log(20) / n)
    return {
        **report,
        "protocol": PROTOCOL,
        "excluded_sparse": plan["excluded_sparse"],
        "worst_case_one_sided_95_lower_pp": round(100 * max(-1, lower), 5),
        "decision": "review sampling before change"
        if lower > 0
        else "retain current ranking",
        "ranking_changed": False,
        "assumptions": "One look, independent channels, enrollment fixed before follow-up. Verify independently.",
    }


def run(args):
    if args.action == "enroll":
        plan = enroll(_read(args.early, FIRST))
        raw = (json.dumps(plan, sort_keys=True, indent=2) + "\n").encode()
        with args.out.open("xb") as f:
            f.write(raw)
        return {
            "channels": len(plan["groups"]),
            "excluded_sparse": plan["excluded_sparse"],
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    raw = Path(args.plan).read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.sha256:
        raise ValueError("Plan differs from the archived digest")
    return assess(
        json.loads(raw, object_pairs_hook=unique_fields), _read(args.later, FINAL)
    )
