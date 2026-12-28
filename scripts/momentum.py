"""Extract inert literals from Sloth v1. Never deserialize untrusted objects."""

import csv
import hashlib
import json
import pickletools
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from reelscore.prospective import summarize
from reelscore.momentum import EARLY, LATER, evaluate, freeze

RAW = "be74d041d5bada889015682e9d69e88f61e2b37c9b41ca7fb9adcc72ae9768f8"
N = 62389
DAYS = [0, 1, 2, 19]


def observations(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != RAW:
        raise ValueError("expected the original Zenodo v1 archive")
    # A single 9-by-62389 column-major block. Skip Python object construction.
    block = []
    memo = {}
    slot = 0
    dates = None
    ints = {"BININT1", "BININT2", "BININT", "LONG1"}
    for op, a, pos in pickletools.genops(raw):
        k = op.name
        if k == "MEMOIZE":
            slot += 1
            continue
        # The pin fixes this layout, including the end of the object-array header.
        if pos <= 286:
            continue
        # Each time series is a flat list of (view count, UTC datetime) pairs.
        # Date bytes are literals. Missing or repeated dates remain unknown.
        if dates is not None:
            if k in ints:
                value = a
            elif k == "SHORT_BINBYTES" and len(a) == 10:
                stamp = date(int.from_bytes(a[:2], "big"), a[2], a[3])
                if not dates:
                    first = stamp
                day = (stamp - first).days
                if day in dates:
                    dates[day] = None
                else:
                    dates[day] = value
            elif k in {"APPEND", "APPENDS"}:
                block.append((first, *[dates.get(i) for i in DAYS]))
                dates = None
            continue
        if k == "EMPTY_LIST":
            dates = {}
        elif k in ("SHORT_BINUNICODE", "BINUNICODE"):
            memo[slot] = a
            block.append(a)
        elif k in ("BINGET", "LONG_BINGET"):
            block.append(memo[a])
        elif k in ints or k in ("BINFLOAT", "NONE", "NEWTRUE", "NEWFALSE"):
            block.append(a)
        elif k not in ("MARK", "FRAME", "APPENDS", "APPEND"):
            raise ValueError((pos, k, len(block)))
        if len(block) == 9 * N:
            break
    if len(block) != 9 * N:
        raise ValueError("incomplete table")
    for j in range(N):
        _title, points, thumbnail, v, _, channel, _, black, dur = block[j::N]
        if v not in thumbnail:
            raise ValueError("unaligned rows")
        yield (v, channel, dur, black, *points)


LABELED = "6e8b8b750100826481d3e1f6169a15ea2b999b90d8eccc6549e8cd7b8357b649"


def sample(rows, low, high, complete=False, since=""):
    counts = Counter(r["video_id"] for r in rows)
    unique = [r for r in rows if counts[r["video_id"]] == 1]
    selected = [
        r
        for r in unique
        if low <= float(r["duration"] or 0) <= high and r["date"] >= since
    ]
    initial = [r for r in selected if all(r[k] for k in EARLY)]
    missing = {r["channel_id"] for r in initial if not r["day19"]}
    valid = [
        r
        for r in initial
        if r["day19"] and (not complete or r["channel_id"] not in missing)
    ]
    early = [{k: r[k] for k in EARLY} for r in valid]
    outcomes = [{k: r[k] for k in LATER} for r in valid]
    plan = freeze(early)
    return {
        "source_rows": len(rows),
        "excluded_repeated_id_rows": len(rows) - len(unique),
        "duration_date_match": len(selected),
        "known_at_day2": len(initial),
        "missing_day19": sum(not r["day19"] for r in initial),
        "retained_before_group_floor": len(valid),
        **evaluate(plan, outcomes),
    }


def key(title):
    # Preserve exact strings, including boundary spaces. These are not account IDs.
    return hashlib.sha256(title.encode()).hexdigest() if title.strip() else ""


def same_day_candidates(rows, minimum=1, maximum=60):
    # Fix the first cohort per display name before looking at later measurements.
    counts = Counter(r["video_id"] for r in rows)
    cohorts = defaultdict(list)
    for r in rows:
        if (
            counts[r["video_id"]] == 1
            and minimum <= float(r["duration"] or 0) <= maximum
            and all(r[k] for k in EARLY)
        ):
            cohorts[r["date"], r["channel_id"]].append(r)
    first = {}
    for (_, channel), videos in sorted(cohorts.items()):
        if len(videos) >= 3:
            first.setdefault(channel, videos)
    return first


def same_day(rows, minimum=1, maximum=60):
    first = same_day_candidates(rows, minimum, maximum)
    early = [{k: r[k] for k in EARLY} for videos in first.values() for r in videos]
    plan = freeze(early)
    valid = {ch for ch, vs in first.items() if all(r["day19"] for r in vs)}
    retained = [g for g in plan["groups"] if g["channel"] in valid]
    later = [
        {k: r[k] for k in LATER} for ch, vs in first.items() if ch in valid for r in vs
    ]
    report = evaluate(dict(plan, groups=retained, inputs=len(later)), later)
    bounds = {}
    for rule, values in report["recent_minus"].items():
        # A missing group cannot reverse a comparison when the picks coincide.
        unknown = sum(
            g["channel"] not in valid and g["picks"]["recent_gain"] != g["picks"][rule]
            for g in plan["groups"]
        )
        net = values["wins"] - values["losses"]
        bounds[rule] = [
            round(100 * (net + i) / len(first), 3) for i in (-unknown, unknown)
        ]
    return dict(
        report,
        # Only use observations already selected on the early data.
        partial_identification=summarize(
            plan["groups"], {r["video_id"]: int(r["day19"])
                             for vs in first.values() for r in vs if r["day19"]}
        ),
        planned_groups=len(first),
        planned_videos=len(early),
        missing_groups=len(first) - len(valid),
        attrition_bounds_pp=bounds,
    )


def read_rows(raw_path):
    raw = []
    for v, channel, dur, _, stamp, *points in observations(raw_path):
        raw.append(
            dict(
                video_id=v,
                channel_id=key(channel),
                duration=dur,
                date=stamp.isoformat(),
                **{
                    f"day{d}": str(x) if x is not None else ""
                    for d, x in zip(DAYS, points)
                },
            )
        )
    return raw


def study(raw_path, labels_path=None):
    raw = read_rows(raw_path)
    result = {
        "same_day": same_day(raw),
        "same_day_12_20": same_day(raw,12,20),
        "archive": RAW,
        "first_observation": [min(r["date"] for r in raw), max(r["date"] for r in raw)],
        "short": sample(raw, 1, 60),
        "brief_length": sample(raw, 12, 20),
        "short_complete_groups": sample(raw, 1, 60, complete=True),
        "short_late": sample(raw, 1, 60, since="2024-11-01"),
    }
    if labels_path:
        if hashlib.sha256(Path(labels_path).read_bytes()).hexdigest() != LABELED:
            raise ValueError("unexpected labeled CSV snapshot")
        with Path(labels_path).open(encoding="utf-8", newline="") as f:
            labels = [
                {**row, "date": "", "channel_id": key(row["channel_title"])}
                for row in csv.DictReader(f)
            ]
        counts = Counter(r["video_id"] for r in raw)
        ref = {r["video_id"]: r for r in raw if counts[r["video_id"]] == 1}
        shared = [r for r in labels if r["video_id"] in ref]
        checks = {}
        for k in ["channel_id", "duration", "day0", "day1", "day2", "day19"]:
            pairs = [
                (str(ref[r["video_id"]][k]), r[k])
                for r in shared
                if ref[r["video_id"]][k] != ""
            ]
            if any(a != b for a, b in pairs):
                raise ValueError(f"literal mismatch in {k}")
            checks[k] = len(pairs)
        result.update(
            labeled_sha256=LABELED,
            matched_literals=checks,
            labeled=sample(labels, 61, float("inf")),
            labeled_61_90=sample(labels, 61, 90),
        )
    return result


if __name__ == "__main__":
    print(json.dumps(study(*sys.argv[1:]), indent=2, allow_nan=False))
