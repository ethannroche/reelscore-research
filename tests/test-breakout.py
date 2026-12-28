"""Tests for temporal separation, eligibility, uncertainty and reproducible HTML."""
import json
from pathlib import Path
from datetime import date
import pytest

from scripts.breakout import examples, rates, fit, evaluate, study
from scripts.breakoutreport import render

DOCS = Path(__file__).resolve().parents[1]/"docs"


def raw(i, **updates):
    result = dict(video_id=str(i), channel_id="creator", day0="1", day1="20", day2="100",
                  day19="300", duration=16, date="2024-10-12")
    return dict(result, **updates)


def test_unique_ids_and_no_artificial_growth():
    x = list(examples([raw(0), raw(0), raw(1, day2="99"), raw(2, day0="21"),
                       raw(3, day2=""),raw(4, duration=61), raw(5), raw(6, day19="")]))
    assert len(x) == 2
    assert rates(x)["accelerating"]["possible_pct"] == [50, 100]
    assert rates(x)["other"]["observed_pct"] is None


def test_embargo_blocks_training_on_later_labels():
    r = [raw(i,date=d) for i,d in enumerate(["2024-10-12","2024-10-13","2024-10-31",
                                             "2024-11-01","2024-11-15","2024-11-16"])]
    a = study(r)
    assert a["embargoed"] == 2
    assert a["test"]["accelerating"]["scored"] == 2
    r[2]["day19"] = "30"
    assert a == study(r)
    r[3]["day19"] = "0"
    x = study(r)["forecast"]
    assert x["hits"] == 1 and x["scores"]["constant"]["forecast_pct"] == 100


def test_smoothing_fallback_and_group_weighting():
    x = list(examples([raw(1), raw(2,day19="50"), raw(3,day19="")]))
    assert fit(x)[()] == 0.5
    z = list(examples([raw(5,day2="5000",day19="5000")]))
    d = evaluate(x,z)
    assert d["scores"]["size_length_acceleration"]["brier"] == 0.25
    with pytest.raises(ValueError):
        fit([x[-1]])


def test_earlier_history_and_later_support_are_visible():
    d = json.loads((DOCS/"Breakout.json").read_text())
    assert d["forecast"] == d["unseen_names"]
    assert sum(x["planned"] for k in ("train","test","later") for x in d[k].values())+d["embargoed"] == 9414
    x,y = d["test"]["accelerating"],d["test"]["other"]
    assert x["hits"]+y["hits"] == d["forecast"]["hits"] == 200
    assert x["scored"]-x["hits"] == 591
    assert x["missing"] == y["missing"] == 0
    scores = d["forecast"]["scores"]
    assert scores["size_length_acceleration"]["brier"] < scores["size_length"]["brier"]
    assert scores["size_length_acceleration"]["equal_name_brier"] > scores["size_length"]["equal_name_brier"]
    html = render(d)
    assert html == (DOCS/"Breakout.html").read_text(encoding="utf-8")
    assert "2,506" in html and "<script" not in html
