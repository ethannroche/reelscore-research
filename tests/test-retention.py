"""Small hand-computable retention examples, independent of any platform account."""
import json

import pytest

from reelscore.cli import main

HEADER = "elapsedVideoTimeRatio,audienceWatchRatio\n"


def sample(tmp_path, rows):
    path = tmp_path / "points.csv"
    path.write_text(HEADER + rows, encoding="utf-8")
    return str(path)


def report(capsys, *args):
    assert main(["retention", *args, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_drop_and_replay_are_distinct_and_not_clipped(tmp_path, capsys):
    path = sample(tmp_path, "0.01,1.00\n0.02,1.20\n0.03,0.89\n")
    r = report(capsys, path, "--duration", "20")
    assert r["observed"] == 3 and r["comparisons"] == 2
    assert r["values"][1] == 1.2
    assert [e["change_pp"] for e in r["events"]] == [-31, 20]
    first = r["events"][0]
    assert [first[k] for k in ("start_s", "boundary_s", "end_s")] == [0.2, 0.4, 0.6]


def test_same_curve_can_hide_different_playback_stops(tmp_path, capsys):
    """100 playbacks, one-second segments. A rewind stays in the same playback."""
    from collections import Counter

    results = []
    for stops_at_60 in range(25):
        early = 24 - stops_at_60
        # Each early stop is balanced by one completer replaying seconds 41 to 60.
        rewind = [*range(1, 61), *range(41, 101)]
        histories = ([range(1, 41)] * early + [range(1, 61)] * stops_at_60
                     + [rewind] * early + [range(1, 101)] * (76 - early))
        assert len(histories) == 100
        assert sum(h[-1] == 60 for h in histories) == stops_at_60
        views = Counter(i for h in histories for i in h)
        rows = "".join(f"{i/100:.2f},{views[i]/100:.2f}\n" for i in range(1, 101))
        results.append(report(capsys, sample(tmp_path, rows), "--duration", "100"))

    first = results[0]
    assert all(r == first for r in results)
    assert first["values"] == [1] * 60 + [.76] * 40
    event, = first["events"]
    assert (event["boundary_s"], event["change_pp"]) == (60, -24)
    assert "cannot identify who left" in first["limits"]


def test_gaps_are_never_bridged_or_filled(tmp_path, capsys):
    path = sample(tmp_path, "0.01,1\n0.02,\n0.03,0.4\n0.05,0\n0.06,0.02\n")
    r = report(capsys, path, "--duration", "11")
    assert r["observed"] == 4 and r["comparisons"] == 1
    assert r["events"] == [] and r["status"] == "partial"
    assert r["values"][1:5] == [None, .4, None, 0]


def test_no_adjacent_measurements_is_explicit(tmp_path, capsys):
    path = sample(tmp_path, "0.49,1\n0.51,.5\n")
    r = report(capsys, path, "--duration", "12")
    assert r["status"] == "insufficient" and r["comparisons"] == 0


def test_exact_threshold_and_deterministic_tie_break(tmp_path, capsys):
    path = sample(tmp_path, ".98,.90\n.99,.85\n1.0,.90\n")
    r = report(capsys, path, "--duration", "100")
    assert [e["change_pp"] for e in r["events"]] == [-5, 5]
    assert [e["boundary_s"] for e in r["events"]] == [98, 99]
    assert report(capsys, path, "--duration", "100", "--min-change-pp", "5.001")["events"] == []


def test_srt_overlap_at_boundary_escapes_markup(tmp_path, capsys):
    path = sample(tmp_path, ".49,.9\n.50,.1\n")
    cues = tmp_path / "cut.srt"
    cues.write_text(
        "1\n00:00:00,000 --> 00:00:04,800\nOutside\n\n"
        "2\n00:00:04,800 --> 00:00:04,900\nBefore\n\n"
        "3\n00:00:04,900 --> 00:00:05,000\n<script>alert(0)</script>\n\n"
        "4\n00:00:05,000 --> 00:00:05,100\nOutside\n", encoding="utf-8-sig")
    out = tmp_path / "private.html"
    r = report(capsys, path, "--duration", "10", "--srt", str(cues), "--html", str(out))
    event = r["events"][0]
    assert event["before_text"] == ["Before"]
    assert event["after_text"] == ["<script>alert(0)</script>"]
    html = out.read_text(encoding="utf-8")
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "Outside" not in html and 'role="img"' in html


def test_crossing_label_matches_both_intervals(tmp_path, capsys):
    path = sample(tmp_path, ".01,.9\n.02,.3\n")
    cues = tmp_path / "cut.srt"
    cues.write_text("00:00:00,010 --> 00:00:00,490\nTwo\nlines.\n")
    r = report(capsys, path, "--duration", "25", "--srt", str(cues))
    event = r["events"][0]
    assert event["before_text"] == event["after_text"] == ["Two lines."]


def test_demo_snapshot_and_no_overwrite(tmp_path, capsys):
    out = tmp_path / "report.html"
    r = report(capsys, "--demo", "--html", str(out))
    assert r["synthetic"] and r["observed"] == 96 and r["comparisons"] == 94
    assert [(e["boundary_s"], e["change_pp"]) for e in r["events"]] == [(6, -24), (14, 12)]
    assert "Synthetic" in out.read_text()
    out.write_text("keep")
    assert main(["retention", "--demo", "--html", str(out)]) == 2
    assert out.read_text() == "keep"


@pytest.mark.parametrize("rows", [
    ".01,NaN", ".01,inf", ".01,-.2", ".01,82%", ".01,1\n.01,2", ".02,1\n.01,.5",
    "0,1", "1.01,1", "0.021,1", ".05,1,2", ".05", ".01,", "",
])
def test_invalid_or_ambiguous_curve(tmp_path, capsys, rows):
    path = sample(tmp_path, rows + "\n")
    assert main(["retention", path, "--duration", "20", "--json"]) == 2
    assert not capsys.readouterr().out


@pytest.mark.parametrize("headers", [
    "elapsedVideoTimeRatio,audienceWatchRatio,video",
    "elapsedVideoTimeRatio,audienceWatchRatio,audienceWatchRatio",
    "elapsedVideoTimeRatio,relativeRetentionPerformance",
])
def test_only_absolute_metric_for_one_video(tmp_path, headers):
    path = tmp_path / "bad.csv"
    path.write_text(headers + "\n.01,.50\n")
    assert main(["retention", str(path), "--duration", "30"]) == 2


@pytest.mark.parametrize("args", [
    [], ["--duration", "0"], ["--duration", "nan"], ["--duration", "1", "--min-change-pp", "-2"],
])
def test_invalid_parameters(tmp_path, args):
    path = sample(tmp_path, ".01,1\n.02,.72\n")
    assert main(["retention", path, *args]) == 2


@pytest.mark.parametrize("cues", [
    "", "bad", "1\n00:00:00,000 --> 00:00:12,200\nToo long",
    "1\n00:00:00,000 --> 00:00:00,300\nA\n\n2\n00:00:00,200 --> 00:00:01,300\nB",
])
def test_bad_or_misaligned_caption_timeline(tmp_path, cues):
    path = sample(tmp_path, ".01,1\n.02,.72\n")
    text = tmp_path / "bad.srt"
    text.write_text(cues)
    assert main(["retention", path, "--duration", "10", "--srt", str(text)]) == 2


def test_standalone_example_matches_current_demo(tmp_path):
    from pathlib import Path

    page = tmp_path / "retention.html"
    assert main(["retention", "--demo", "--html", str(page)]) == 0
    example = Path(__file__).resolve().parents[1] / "docs" / "Retention.html"
    assert example.read_text(encoding="utf-8") == page.read_text(encoding="utf-8")


def test_percentage_point_oracle_over_sparse_series(tmp_path, capsys):
    """Compare against an independent integer calculation over 50 sample curves."""
    import random

    source = random.Random(512)
    for _ in range(50):
        observations = [source.randrange(0, 161) if source.random() < .75 else None for _ in range(100)]
        rows = "".join(f"{i / 100:.2f},{v / 100:.2f}\n"
                       for i, v in enumerate(observations, 1) if v is not None)
        r = report(capsys, sample(tmp_path, rows), "--duration", "100")
        adjacent = [(i, b - a) for i, (a, b) in enumerate(zip(observations, observations[1:]), 1)
                    if a is not None and b is not None]
        assert r["comparisons"] == len(adjacent)
        expected = sorted((i, delta) for i, delta in adjacent if abs(delta) >= 5)
        assert sorted((e["boundary_s"], e["change_pp"]) for e in r["events"]) == expected
