"""The winner must be selected before seeing later views."""

import json
from hashlib import sha256

import pytest

from reelscore import cli
from reelscore.momentum import EARLY, LATER, evaluate, freeze
from scripts.momentum import observations, same_day


def early(prefix="a"):
    # Most recent growth favors A, accumulated views B and two-day growth C.
    return [
        dict(zip(EARLY, [prefix + i, prefix, *map(str, counts)]))
        for i, counts in zip("ABC", [(30, 35, 65), (100, 101, 103), (1, 65, 66)])
    ]


def final(prefix="a"):
    return [
        dict(zip(LATER, [prefix + i, str(n)])) for i, n in zip("ABC", (95, 120, 89))
    ]


def test_gain_not_latest_total():
    rows = early()
    p = freeze(rows)
    assert p == freeze(list(reversed(rows)))
    assert list(p["groups"][0]["picks"].values()) == ["aA", "aB", "aC"]
    before = json.dumps(p)
    scores = evaluate(p, final())
    assert scores["hits"] == {"recent_gain": 1, "total_views": 0, "two_day_gain": 0}
    assert scores["recent_minus"]["total_views"]["paired_95pct_pp"] is None
    altered = final()
    altered[1]["day19"] = "999"
    assert evaluate(p, altered)["hits"]["total_views"] == 1
    assert json.dumps(p) == before


def test_ties_and_downward_corrections():
    x = early()
    x[2]["day1"] = "36"
    assert freeze(x)["groups"][0]["picks"]["recent_gain"] == "aA"
    y = final()
    y[1]["day19"] = "133"
    y[2]["day19"] = "0"
    scores = evaluate(freeze(x), y)
    assert scores["random_expected_pct"] == 66.667
    assert scores["count_declines_after_day2"] == 1
    assert scores["hits"]["total_views"] == scores["hits"]["recent_gain"] == 1


@pytest.mark.parametrize(
    "mutation",
    [
        {"video_id": ""},
        {"channel_id": " "},
        {"day0": "-1"},
        {"day1": "nan"},
        {"day2": "1.5"},
        {"day19": "1"},
        {"day2": None},
        {"day1": " 2"},
    ],
)
def test_late_column_or_invalid_value(mutation):
    rows = early()
    rows[0].update(mutation)
    with pytest.raises(ValueError):
        freeze(rows)


def test_locked_cohort():
    with pytest.raises(ValueError, match="duplicate"):
        freeze(early() + early())
    with pytest.raises(ValueError, match="three"):
        freeze(early()[:2])
    plan = freeze(early() + early("b")[:2])
    assert plan["excluded_sparse"] == 2
    with pytest.raises(ValueError, match="missing day19"):
        evaluate(plan, final()[:2])
    with pytest.raises(ValueError, match="duplicate"):
        evaluate(plan, final() + final())
    plan["groups"][0]["picks"]["recent_gain"] = "aB"
    with pytest.raises(ValueError, match="invalid frozen"):
        evaluate(plan, final())


def test_first_day_not_first_complete_day():
    def cohort(name, stamp):
        return [
            dict(r, channel_id=name[0], duration=16, date=stamp, day19=y["day19"])
            for r, y in zip(early(name), final(name))
        ]

    missing = cohort("a1", "2024-01-01")
    missing[0]["day19"] = ""
    result = same_day(cohort("a2", "2024-01-05") + missing + cohort("b", "2024-02-02"))
    assert result["planned_groups"] == 2 and result["missing_groups"] == 1
    assert result["attrition_bounds_pp"]["total_views"] == [0.0, 100.0]


def test_reader_rejects_unrecognized_inputs(tmp_path):
    f = tmp_path / "different.dat"
    f.write_bytes(b"no")
    with pytest.raises(ValueError, match="Zenodo"):
        next(observations(f))


def test_cli_and_receipt(tmp_path, capsys):
    src = tmp_path / "counts.csv"
    src.write_text(
        "video_id,channel_id,day0,day1,day2\nA,x,1,2,3\nB,x,3,4,9\nC,x,3,3,9\n"
    )
    later = tmp_path / "next.csv"
    later.write_text("video_id,day19\nA,8\nB,13\nC,23\n")
    plan = tmp_path / "plan.json"
    cmd = ["momentum", "freeze", str(src), "--out", str(plan)]
    assert cli.main(cmd) == 0
    digest = json.loads(capsys.readouterr().out)["sha256"]
    assert digest == sha256(plan.read_bytes()).hexdigest()
    assert cli.main(cmd) == 2
    score = ["momentum", "score", str(plan), str(later), "--sha256", digest]
    assert cli.main(score) == 0
    assert json.loads(capsys.readouterr().out)["hits"]["recent_gain"] == 1
    plan.write_bytes(plan.read_bytes() + b" ")
    assert cli.main(score) == 2
    src.write_text("video_id,channel_id,day0,day1,day2,day19\n")
    assert cli.main(cmd) == 2 and "expected only" in capsys.readouterr().err
