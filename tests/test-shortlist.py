import json
from pathlib import Path
from statistics import median

import pytest

from reelscore import cli
from reelscore.backtest import load
from reelscore.collect import merge
from reelscore.shortlist import html, screen


def sample(counts):
    return [
        {
            "platform": "youtube_shorts",
            "niche": "demo",
            "account": "@a",
            "post_id": str(i),
            "posted_at": "2026-11-12T00:00:00Z",
            "collected_at": "2026-12-02T00:00:00Z",
            "duration_s": "16",
            "views": str(v),
        }
        for i, v in enumerate(counts)
    ]


def target(rows):
    return next(r for r in screen(rows)["results"] if r["post_id"] == "0")


@pytest.mark.parametrize(
    "counts,outcome",
    [
        ([1000, 1000, 1000, 1000, 1000], "review"),
        ([1000, 1000, 1000, 4000, 6000], "sensitive"),
        ([10, 10, 1000, 1000, 1000], "small_base"),
        ([0] * 6, "small_base"),
        ([2000] * 6, "below_threshold"),
    ],
)
def test_extrema_equal_exhaustive_deletion(counts, outcome):
    r = target(sample([2000] + counts))
    medians = [median(counts[:i] + counts[i + 1 :]) for i in range(len(counts))]
    assert r["median_range"] == [min(medians), max(medians)]
    assert r["decision"] == outcome
    assert "0" not in r["peer_ids"]


def test_peers_exclude_other_channels_immature_and_unmatched():
    rows = sample([2000] + [1000] * 5 + [10000] * 4)
    rows[6]["account"] = "@b"
    rows[7]["posted_at"] = "2026-12-01T00:00:00Z"
    rows[8]["duration_s"] = "25"
    rows[9]["posted_at"] = "2026-10-01T00:00:00Z"
    assert target(rows)["peer_count"] == 5
    assert screen(rows)["excluded"] == {"outside_age": 1, "outside_duration": 1, "sparse": 2}
    assert screen(rows) == screen(rows[::-1])
    assert screen(rows, min_peers=6)["matched"] == 0


@pytest.mark.parametrize(
    "change",
    [
        {"posted_at": "2026-12-03T00:00:00Z"},
        {"collected_at": "2026-12-03T00:00:00Z"},
        {"account": " "},
        {"duration_s": "nan"},
        {"post_id": "1"},
        {"niche": "different"},
        {"views": "-2"},
        {"posted_at": "2026-12-01"},
    ],
)
def test_bad_observations(change):
    rows = sample([1, 2])
    rows[0].update(change)
    with pytest.raises(ValueError):
        screen(rows)


def test_cli_escapes_untrusted_values_and_preserves_report(tmp_path, capsys):
    rows = sample([3000] + [1000] * 5)
    for row in rows:
        row["account"] = "<script>bad()</script>"
    rows[0].update(post_id='"><img>', url="javascript:bad()")
    path, out = tmp_path / "data.csv", tmp_path / "brief.html"
    merge(path, rows)
    args = ["shortlist", "--corpus", str(path), "--market", "youtube_shorts/demo"]
    assert cli.main(args + ["--json", "--html", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["comparison"]["omission_passes"] == 1
    page = out.read_text()
    assert all(bad not in page for bad in ("<script>", "<img>", "javascript:"))
    assert cli.main(args + ["--html", str(out)]) == 2
    assert out.read_text() == page
    assert cli.main(args + ["--duration", "nan"]) == 2
    assert cli.main(args + ["--market", "missing"]) == 2


def test_synthetic_walkthrough_and_documented_counts(tmp_path):
    from scripts.example import write

    path = tmp_path / "example.csv"
    write(path)
    with pytest.raises(FileExistsError):
        write(path)
    markets = load(path)
    assert list(markets) == ["synthetic/studio"]
    rows = markets["synthetic/studio"]
    assert all(row["source"] == "synthetic" and not row["url"] for row in rows)
    report = screen(rows)
    assert report["matched"] == report["observed"] == 192
    assert report["comparison"] == {
        "full_median_passes": 12,
        "omission_passes": 12,
        "review_accounts": 6,
        "k": 10,
        "raw_top_k_accounts": 4,
        "review_top_k_accounts": 5,
    }
    example = Path(__file__).resolve().parents[1] / "docs/Synthetic references.html"
    assert html(report) == example.read_text(encoding="utf-8")
    assert "https://" not in html(report)


@pytest.mark.parametrize(
    "bad",
    [
        "post_id,views,views,account,duration_s,collected_at,posted_at,platform,niche",
        "post_id,views,account,duration_s,collected_at,posted_at,platform,niche\n1,2,3",
        "post_id,views,account,duration_s,collected_at,posted_at,platform,niche\n1,2,3,4,5,6,7,8,9",
    ],
)
def test_invalid_csv_rejected_before_any_output(tmp_path, bad):
    path = tmp_path / "data.csv"
    path.write_text(bad)
    out = tmp_path / "review.html"
    assert cli.main(["shortlist", "--corpus", str(path), "--market", "x/y", "--html", str(out)]) == 2
    assert not out.exists()


def test_sparse_candidates_reported_for_review():
    result = screen(sample([1, 2, 3]))
    assert result["sparse"] == [{"post_id": str(i), "peer_count": 2} for i in range(3)]
    assert result["raw_leader"] is None
