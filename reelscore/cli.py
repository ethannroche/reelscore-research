"""reelscore: grade a short vertical video before it posts."""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from . import backtest as bt
from . import calibrate as cal
from . import compare as cmp
from . import corpus_model as cm
from .features import measure
from .score import grade
from .text import caption_features, hook_features


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _grade_one(path: str, hook: str | None, caption: str | None, ocr: bool) -> dict:
    m = measure(path, ocr=ocr)
    if hook:
        m.update(hook_features(hook))
    if caption:
        m.update(caption_features(caption))
    return grade(m)


def _collect(a) -> int:
    import os

    from .collect import instagram, merge, tiktok, youtube
    rows: list[dict] = []
    accounts = []
    for acct in a.accounts:
        if acct.endswith(".txt") and Path(acct).exists():
            accounts += [l.strip() for l in Path(acct).read_text().splitlines() if l.strip() and not l.startswith("#")]
        else:
            accounts.append(acct)
    a.accounts = accounts
    for acct in a.accounts:
        try:
            if a.source == "youtube":
                rows += youtube.collect(acct, a.niche, os.environ["YOUTUBE_API_KEY"], a.max)
            elif a.source == "instagram":
                rows += instagram.public(acct, a.niche, os.environ["IG_USER_ID"], os.environ["IG_TOKEN"], a.max)
            elif a.source == "tiktok-owner":
                rows += tiktok.collect(os.environ["TIKTOK_TOKEN"], a.niche, acct, max_videos=a.max)
            else:
                rows += instagram.owner(acct, a.niche, os.environ["IG_TOKEN"],
                                        os.environ.get("IG_USERNAME", acct), a.max)
        except KeyError as e:
            print(f"missing environment variable {e}", file=sys.stderr)
            return 2
        except Exception as e:  # one bad account should not lose the rest
            print(f"{acct}: {e}", file=sys.stderr)
    merge(Path(a.out), rows)
    print(f"{len(rows)} posts from {len(a.accounts)} accounts -> {a.out}")
    return 0


def _market(a) -> int:
    import os

    from . import report
    from .collect import merge, youtube
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        print("missing environment variable YOUTUBE_API_KEY", file=sys.stderr)
        return 2
    hits: dict[str, int] = {}
    for q in a.queries:
        for c in youtube.discover(q, key, a.channels):
            hits[c["channel_id"]] = hits.get(c["channel_id"], 0) + c["hits"]
    ids = sorted(hits, key=lambda c: -hits[c])[:a.channels]
    rows, failed = [], 0
    for cid in ids:
        try:
            rows += youtube.collect(cid, a.niche, key, 150)
        except Exception as e:  # one bad channel should not lose the rest
            failed += 1
            print(f"{cid}: {e}", file=sys.stderr)
    merge(Path(a.corpus), rows)
    print(f"{len(rows)} Shorts from {len(ids) - failed} channels -> {a.corpus}")
    print(json.dumps(bt.run(Path(a.corpus)).get(f"youtube_shorts/{a.niche}", {}), indent=2))
    report.write(Path(a.corpus), Path(a.out))
    print(f"results table -> {a.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="reelscore", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grade", help="grade one or more videos")
    g.add_argument("videos", nargs="+")
    g.add_argument("--hook", help="the first spoken or written line")
    g.add_argument("--caption", help="the post caption, or @file to read it from a file")
    g.add_argument("--no-ocr", action="store_true")
    g.add_argument("--json", action="store_true")
    rv = sub.add_parser("review", help="rank local edits under one or more editorial profiles")
    source = rv.add_mutually_exclusive_group(required=True)
    source.add_argument("manifest", nargs="?", type=Path, help="JSON file with clips, profiles and optional baseline")
    source.add_argument("--demo", action="store_true", help="build two four-second synthetic test clips")
    rv.add_argument("--html", type=Path, help="write a standalone offline report to a new file")
    rv.add_argument("--ocr", action="store_true", help="sample burned-in captions with Tesseract")
    rv.add_argument("--json", action="store_true", help="emit measurements, rankings, deltas and violations")
    rv.add_argument("--require-pass", action="store_true", help="exit 1 if any profile has no passing edit")
    rt = sub.add_parser("retention", help="locate changes in a local watch-ratio curve")
    source = rt.add_mutually_exclusive_group(required=True)
    source.add_argument("curve", nargs="?", type=Path, help="one video's elapsedVideoTimeRatio,audienceWatchRatio CSV")
    source.add_argument("--demo", action="store_true", help="use a 20-second synthetic example")
    rt.add_argument("--duration", help="exact video length in seconds, required with CSV")
    rt.add_argument("--srt", type=Path, help="optional plain SRT from the same cut")
    rt.add_argument("--min-change-pp", default="5", help="absolute change in percentage points, default 5")
    rt.add_argument("--html", type=Path, help="write an offline timeline to a new file")
    rt.add_argument("--json", action="store_true", help="include all observed and missing segments")
    c = sub.add_parser("calibrate", help="fit weights to logged results")
    c.add_argument("--log", default="data/results.csv")
    b = sub.add_parser("backtest", help="walk-forward test per market on a dated corpus")
    b.add_argument("--corpus", default="data/corpus.csv")
    holdout = sub.add_parser("holdout", help="compare frozen predictions to channel medians on the last quarter of posts")
    holdout.add_argument("--corpus", type=Path, default=Path("data/corpus.csv"))
    k = sub.add_parser("compare", help="our scores beside a third-party predictor")
    k.add_argument("--ours", type=Path, required=True, help="JSON from grade --json")
    k.add_argument("--higgsfield", type=Path, required=True, help="directory of matching JSON exports")
    col = sub.add_parser("collect", help="pull posts into the corpus through official APIs")
    col.add_argument("source", choices=["youtube", "instagram", "instagram-owner", "tiktok-owner"])
    col.add_argument("accounts", nargs="+", help="handles or ids (instagram-owner: your IG user id)")
    col.add_argument("--niche", required=True)
    col.add_argument("--out", default="data/corpus.csv")
    col.add_argument("--max", type=int, default=200)
    rp = sub.add_parser("report", help="write a local results table")
    rp.add_argument("--corpus", default="data/corpus.csv")
    rp.add_argument("--out", default="docs/RESULTS.md")
    mk = sub.add_parser("market", help="YouTube: discover channels, collect, backtest and report in one go")
    mk.add_argument("niche")
    mk.add_argument("queries", nargs="+", help="search phrases that describe the niche")
    mk.add_argument("--channels", type=int, default=50)
    mk.add_argument("--corpus", default="data/corpus.csv")
    mk.add_argument("--out", default="docs/RESULTS.md")
    d = sub.add_parser("discover", help="find YouTube channels posting Shorts on a topic")
    d.add_argument("query")
    d.add_argument("--max", type=int, default=50)
    h = sub.add_parser("hookcheck", help="does the hook sub-score predict reels skip rate?")
    h.add_argument("--log", default="data/hookcheck.csv", help="CSV with columns hook,skip_rate")
    pr = sub.add_parser("predict", help="score an unposted caption against a market corpus")
    pr.add_argument("--corpus", default="data/corpus.csv")
    pr.add_argument("--market", required=True, help="platform/niche, e.g. youtube_shorts/finance")
    pr.add_argument("--account", required=True)
    pr.add_argument("--caption", required=True, help="text, or @file")
    pr.add_argument("--duration", type=float, default=0)
    pr.add_argument("--at", help="planned post time, ISO 8601 with offset")
    sl = sub.add_parser("shortlist", help="screen historical references against matched same-account peers")
    sl.add_argument("--corpus", type=Path, default=Path("data/corpus.csv"))
    sl.add_argument("--market", required=True, help="platform/niche")
    sl.add_argument("--duration", type=float, default=16)
    sl.add_argument("--tolerance", type=float, default=4)
    sl.add_argument("--min-peers", type=int, default=5)
    sl.add_argument("--floor", type=int, default=1000, help="minimum robust peer median in views")
    sl.add_argument("--multiple", type=float, default=2)
    sl.add_argument("--json", action="store_true", help="include all decisions and peer IDs")
    sl.add_argument("--html", type=Path, help="write an offline brief to a new path")
    momentum = sub.add_parser("momentum", help="freeze and evaluate early momentum picks")
    actions = momentum.add_subparsers(dest="action", required=True)
    freeze = actions.add_parser("freeze", help="seal picks using only day 0, 1 and 2")
    freeze.add_argument("early", type=Path)
    freeze.add_argument("--out", type=Path, required=True)
    evaluate = actions.add_parser("score", help="score the original picks against day 19")
    evaluate.add_argument("plan", type=Path)
    evaluate.add_argument("later", type=Path)
    evaluate.add_argument("--sha256", required=True)
    trial = sub.add_parser("finance-trial", help="Enroll timed finance observations and bound missing outcomes")
    tasks = trial.add_subparsers(dest="action", required=True)
    enroll = tasks.add_parser("enroll", help="Freeze early observations before day 19")
    enroll.add_argument("early", type=Path)
    enroll.add_argument("--out", type=Path, required=True)
    assess = tasks.add_parser("assess", help="Evaluate a complete or partial follow-up")
    assess.add_argument("plan", type=Path)
    assess.add_argument("later", type=Path)
    assess.add_argument("--sha256", required=True)
    hooks = sub.add_parser("hooks", help="compare matched organic openings across two time periods")
    modes = hooks.add_subparsers(dest="action", required=True)
    lock = modes.add_parser("freeze", help="match posts before joining week-one outcomes")
    lock.add_argument("early", type=Path)
    lock.add_argument("--split", required=True, help="UTC start of later period")
    lock.add_argument("--feature", default="style", help="style, question, specific, stakes, second_person or setup_opener")
    lock.add_argument("--test")
    lock.add_argument("--control")
    lock.add_argument("--out", type=Path, required=True)
    read = modes.add_parser("score", help="audit a frozen comparison against day-seven views")
    read.add_argument("plan", type=Path)
    read.add_argument("later", type=Path)
    read.add_argument("--sha256", required=True)
    read.add_argument("--html", type=Path)
    a = p.parse_args(argv)

    if a.cmd == "hooks":
        from .hooks import command
        try:
            print(json.dumps(command(a), indent=2, allow_nan=False))
            return 0
        except (OSError, ValueError, csv.Error, KeyError, TypeError, OverflowError) as exc:
            print(f"hooks: {exc}", file=sys.stderr)
            return 2

    if a.cmd == "retention":
        from . import retention
        try:
            result = retention.run(a)
            if a.html:
                page = retention.html(result)
                with a.html.open("x", encoding="utf-8") as out:
                    out.write(page)
            print(json.dumps(result, indent=2, allow_nan=False) if a.json else retention.render(result))
            return 0
        except (OSError, ValueError, csv.Error) as exc:
            print(f"retention: {exc}", file=sys.stderr)
            return 2

    if a.cmd in ("momentum", "finance-trial"):
        if a.cmd == "finance-trial":
            from .prospective import run as momentum_run
        else:
            from .momentum import run as momentum_run
        try:
            print(json.dumps(momentum_run(a), indent=2, allow_nan=False))
            return 0
        except (KeyError, OSError, TypeError, ValueError, csv.Error) as exc:
            print(f"{a.cmd}: {exc}", file=sys.stderr)
            return 2

    if a.cmd == "shortlist":
        from . import shortlist
        try:
            result = shortlist.screen(shortlist.read_market(a.corpus, a.market), duration=a.duration,
                                      tolerance=a.tolerance, min_peers=a.min_peers,
                                      floor=a.floor, multiple=a.multiple)
            if a.html:
                page = shortlist.html(result)
                with a.html.open("x", encoding="utf-8") as out:
                    out.write(page)
            print(json.dumps(result, indent=2, allow_nan=False) if a.json else shortlist.render(result))
            return 0
        except (KeyError, OSError, TypeError, ValueError, csv.Error) as exc:
            print(f"shortlist: {exc}", file=sys.stderr)
            return 2

    if a.cmd == "review":
        from .review import render, review
        try:
            if a.demo:
                from .demo import make_clips
                with tempfile.TemporaryDirectory() as tmp:
                    manifest = make_clips(Path(tmp))
                    result = review(manifest, base_dir=Path(tmp), ocr=a.ocr)
            else:
                manifest = json.loads(a.manifest.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
                result = review(manifest, base_dir=a.manifest.parent, ocr=a.ocr)
            if a.html:
                from .brief import html
                page = html(result)
                with a.html.open("x", encoding="utf-8") as out:
                    out.write(page)
            print(json.dumps(result, indent=2, allow_nan=False) if a.json else render(result))
        except (ValueError, OSError, subprocess.CalledProcessError) as e:
            print(f"review: {e}", file=sys.stderr)
            return 2
        return int(a.require_pass and any(p["pick"] is None for p in result["profiles"].values()))

    if a.cmd in {"backtest", "report", "predict"} and not Path(a.corpus).is_file():
        p.error("supply a CSV with --corpus or run python -m scripts.example and use --corpus data/example.csv")

    if a.cmd == "collect":
        return _collect(a)

    if a.cmd == "report":
        from . import report
        try:
            print(report.write(Path(a.corpus), Path(a.out)))
        except (KeyError, ValueError, OSError) as exc:
            print(f"report: {exc}", file=sys.stderr)
            return 2
        return 0

    if a.cmd == "market":
        return _market(a)

    if a.cmd == "discover":
        import os

        from .collect import youtube
        print(json.dumps(youtube.discover(a.query, os.environ["YOUTUBE_API_KEY"], a.max), indent=2))
        return 0

    if a.cmd == "hookcheck":
        print(json.dumps(cal.hookcheck(Path(a.log)), indent=2))
        return 0

    if a.cmd == "predict":
        cap = Path(a.caption[1:]).read_text() if a.caption.startswith("@") else a.caption
        rows = bt.load(Path(a.corpus)).get(a.market, [])
        new = {"account": a.account, "caption": cap, "duration_s": a.duration, "posted_at": a.at or ""}
        print(json.dumps(cm.predict_new(rows, new), indent=2))
        return 0

    if a.cmd == "compare":
        if not a.higgsfield.is_dir():
            k.error("--higgsfield must be a directory containing JSON exports")
        try:
            rows = cmp.table(a.ours, a.higgsfield)
        except (KeyError, OSError, ValueError, TypeError) as exc:
            k.error(f"invalid comparison input: {exc}")
        print(json.dumps({"rows": rows, "agreement": cmp.agreement(rows)}, indent=2))
        return 0

    if a.cmd == "holdout":
        from .holdout import evaluate

        try:
            results = {k: evaluate(rows) for k, rows in sorted(bt.load(a.corpus).items())}
            print(json.dumps(results, indent=2, allow_nan=False))
        except (KeyError, ValueError, OSError) as exc:
            print(f"holdout: {exc}", file=sys.stderr)
            return 2
        return 0

    if a.cmd == "backtest":
        try:
            print(json.dumps(bt.run(Path(a.corpus)), indent=2, allow_nan=False))
        except (KeyError, ValueError, OSError) as exc:
            print(f"backtest: {exc}", file=sys.stderr)
            return 2
        return 0

    if a.cmd == "calibrate":
        if not Path(a.log).is_file():
            c.error("supply a results CSV with --log (see docs/METHOD.md)")
        print(json.dumps(cal.fit(Path(a.log)), indent=2))
        return 0

    caption = a.caption
    if caption and caption.startswith("@"):
        caption = Path(caption[1:]).read_text()
    results = [_grade_one(v, a.hook, caption, not a.no_ocr) for v in a.videos]
    results.sort(key=lambda r: -r["total"])
    if a.json:
        print(json.dumps(results, indent=2))
        return 0
    print(f"weights: {results[0]['weights_basis']}")
    for r in results:
        s = r["scores"]
        print(f"\n{r['total']:>3}  {r['file']}  ({r['measured']['duration']:.1f} s)")
        print(f"     hook {s['hook']}  pace {s['pace']}  sound-off {s['sound_off']}  "
              f"audio {s['audio']}  share {s['share']}")
        for n in r["fix_first"]:
            print(f"     - {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
