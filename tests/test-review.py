"""Offline review contract, with real FFmpeg media and synthetic scoring controls."""

import json
import subprocess

import numpy as np
import pytest

from reelscore import cli, features, review
from reelscore.demo import make_clips
from reelscore.calibrate import spearman
from reelscore.score import DEFAULT_WEIGHTS


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    directory = tmp_path_factory.mktemp("review")
    path = directory / "review.json"
    path.write_text(json.dumps(make_clips(directory)))
    return path


def test_demo_detects_exact_interval_and_rejects_wrong_shape(demo, capsys):
    assert cli.main(["review", str(demo), "--json", "--require-pass"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["profiles"]["landscape"]["pick"] is None
    mobile = report["profiles"]["mobile"]
    assert mobile["pick"] == "recut"
    fixed, draft = mobile["ranking"]
    assert fixed["passes"] and not draft["passes"]
    assert fixed["delta"]["total"] == fixed["total"] - draft["total"] > 0
    spans = {v["rule"]: v["spans"] for v in draft["violations"]}
    assert spans["max_silence_s"] == [{"start_s": 1.0, "end_s": 3.0, "duration_s": 2.0}]
    assert spans["max_still_s"][0]["start_s"] == pytest.approx(1, abs=0.11)
    assert spans["max_still_s"][0]["end_s"] == pytest.approx(3, abs=0.11)
    assert cli.main(["review", str(demo)]) == 0
    assert "1.00 to 3.00 s" in capsys.readouterr().out


def test_multiple_profiles_hook_edits_and_one_measurement_per_file(demo, monkeypatch):
    def single_file(*args, **kwargs):
        nonlocal calls
        calls += 1
        return features.measure(*args, **kwargs)
    calls = 0
    monkeypatch.setattr(review, "measure", single_file)
    clips = [{"id": "setup", "file": "recut.mov", "hook": "Hello there",
              "caption": "Send this to your friend. What do you think? #one #two #three"},
             {"id": "specific", "file": "recut.mov", "hook": "Your job interview in 5 minutes?", "caption": "OK"}]
    profiles = {key: {"weights": {k: int(k == key) for k in DEFAULT_WEIGHTS}} for key in ("hook", "share")}
    profiles["needs-captions"] = {"min_sound_off": 20, "min_caption_coverage": 0.1}
    out = review.review({"clips": clips, "profiles": profiles}, base_dir=demo.parent)
    assert calls == 1
    assert out["profiles"]["hook"]["pick"] == "specific"
    assert out["profiles"]["share"]["pick"] == "setup"
    assert out["profiles"]["needs-captions"]["pick"] is None
    assert all(v["actual"] is None for v in out["profiles"]["needs-captions"]["ranking"][0]["violations"])


def test_hard_rules_outrank_score_with_stable_ties(demo):
    clips = [{"id": "first", "file": "recut.mov", "hook": "Hi everyone"},
             {"id": "second", "file": "recut.mov", "hook": "Hi everyone"},
             {"id": "third", "file": "draft.mov", "hook": "Your interview starts in 5 minutes?"}]
    profile = {"weights": {k: int(k == "hook") for k in DEFAULT_WEIGHTS}, "max_silence_s": 1}
    out = review.review({"clips": clips, "profiles": {"test": profile}}, base_dir=demo.parent)
    ranked = out["profiles"]["test"]["ranking"]
    assert [r["id"] for r in ranked] == ["first", "second", "third"]
    assert ranked[0]["total"] == ranked[1]["total"] < ranked[2]["total"]
    assert out["profiles"]["test"]["pick"] == "first" and not ranked[2]["passes"]


@pytest.mark.parametrize("profile", [
    {"minimum_total": 50}, {"min_total": False}, {"min_total": float("nan")},
    {"max_duration_s": float("inf")}, {"min_caption_coverage": 1.1}, {"min_aspect": 2, "max_aspect": 1},
    {"weights": {"hook": 1}}, {"weights": dict.fromkeys(DEFAULT_WEIGHTS, 0)},
    {"weights": {**DEFAULT_WEIGHTS, "audio": -1}},
])
def test_invalid_profile_rejected_before_decode(profile):
    with pytest.raises(ValueError) as exc:
        review.review({"clips": [{"id": "A", "file": "missing.mov"}], "profiles": {"test": profile}})
    assert "local file" not in str(exc.value)


def test_invalid_clip_or_duplicate_json_key_is_actionable(tmp_path, capsys):
    path = tmp_path / "edits.json"
    for data, reason in [
        ('{"clips":[],"clips":[]}', "duplicate JSON key"),
        (json.dumps({"clips": [{"id": "a", "file": "a"}] * 2, "profiles": {"a": {}}}), "duplicate clip id"),
        (json.dumps({"clips": [{"id": "a", "file": "a"}], "baseline": "b", "profiles": {"a": {}}}), "baseline"),
        (json.dumps({"clips": [{"id": "a", "file": "a"}], "profiles": {"a": {}}}), "local file"),
    ]:
        path.write_text(data)
        assert cli.main(["review", str(path)]) == 2
        output = capsys.readouterr()
        assert reason in output.err and not output.out and "Traceback" not in output.err


def test_missing_ocr_degrades_and_required_audio_never_passes_silent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(features.shutil, "which", lambda _: None)
    path = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=270x480:d=1", str(path)], check=True)
    assert cli.main(["grade", str(path), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)[0]
    assert result["measured"]["caption_coverage"] is None
    assert all("None s" not in note for note in result["fix_first"])
    out = review.review({"clips": [{"id": "silent", "file": str(path)}],
                         "profiles": {"speech": {"max_first_sound_s": 0.3}, "silent": {"max_duration_s": 1}}})
    assert out["profiles"]["speech"]["pick"] is None
    assert out["profiles"]["silent"]["pick"] == "silent"


def test_audio_ends_before_picture():
    m = features.audio_features(np.ones(16000), 3.0)
    assert m["silence_spans"] == [{"start_s": 1.0, "end_s": 3.0, "duration_s": 2.0}]


def test_spearman_handles_constant_and_tied_scores():
    assert spearman(np.ones(20), np.ones(20)) == 0.0
    assert spearman(np.array([1, 1, 3]), np.array([2, 1, 3])) == pytest.approx(3 ** 0.5 / 2)


def test_demo_html_is_shareable_and_never_overwritten(tmp_path, capsys):
    page = tmp_path / "Report.html"
    assert cli.main(["review", "--demo", "--html", str(page), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["profiles"]["mobile"]["pick"] == "recut"
    body = page.read_text()
    assert "Synthetic delivery test" in body and "1.00 to 3.00 s" in body and "No edit passes" in body
    assert "Your interview" not in body and "draft.mov" not in body and "https://" not in body
    assert cli.main(["review", "--demo", "--html", str(page)]) == 2
    assert "File exists" in capsys.readouterr().err and body == page.read_text()


def test_html_escapes_labels_and_excludes_private_text(demo):
    from reelscore.brief import html

    bad = '<script>alert("no")</script>'
    manifest = {"project": bad, "clips": [{"id": bad, "file": "draft.mov", "caption": "private copy"}],
                "profiles": {bad: {}}}
    report = review.review(manifest, base_dir=demo.parent)
    report["measurements"][bad]["text_at_open"] = "private OCR"
    body = html(report)
    assert "<script>" not in body and "&lt;script&gt;" in body
    assert "private" not in body and "draft.mov" not in body


@pytest.mark.parametrize("hits,limit,passes", [(7, 0.88, False), (5, 0.625, True)])
def test_caption_threshold_uses_exact_sample_share(monkeypatch, demo, hits, limit, passes):
    from reelscore.brief import _edit

    reads = iter(["two words"] * hits + [""] * (8 - hits) + ["opening text"])
    monkeypatch.setattr(features, "text_on_screen", lambda *args: next(reads))
    coverage = features.caption_coverage("fixture", 4)
    assert coverage["caption_coverage"] == hits / 8
    measured = features.measure(str(demo.parent / "recut.mov"), ocr=False)
    result = review._evaluate("recut", {**measured, **coverage},
                              {"min_caption_coverage": limit}, DEFAULT_WEIGHTS, "test")
    assert result["passes"] is passes
    assert f"Text in {hits / 8:.1%}" in _edit(result, {**measured, **coverage})
