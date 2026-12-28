"""Turn measurements into five checklist scores (0..100) and one total.

Default weights are editorial choices. See docs/METHOD.md for limitations.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT_WEIGHTS = {"hook": 0.35, "pace": 0.20, "sound_off": 0.15, "audio": 0.10, "share": 0.20}
WEIGHTS_FILE = Path("data/weights.json")


def _ramp(x: float, bad: float, good: float) -> float:
    """0 at `bad`, 1 at `good`, straight line between, works in either direction."""
    if x is None:
        return 0.0
    if good == bad:
        return 1.0
    v = (x - bad) / (good - bad)
    return max(0.0, min(1.0, v))


def load_weights() -> tuple[dict, str]:
    if WEIGHTS_FILE.exists():
        saved = json.loads(WEIGHTS_FILE.read_text())
        return saved["weights"], saved.get("basis", "fitted")
    return dict(DEFAULT_WEIGHTS), "priors (not fitted to results yet)"


def sub_scores(m: dict) -> tuple[dict, list[str]]:
    notes: list[str] = []
    dur = m["duration"]

    # HOOK: something moves, sounds and reads inside the first second; the line is about the viewer.
    parts = [
        _ramp(m["motion_first_1s"], 0.0, 0.02),
        _ramp(m["first_sound_s"] if m["first_sound_s"] is not None else 3.0, 1.0, 0.15),
        1.0 if len((m.get("text_at_open") or "").split()) >= 2 else 0.0,
        _ramp(m["first_frame_contrast"], 0.05, 0.22),
    ]
    if "hook_words" in m:
        line = 0.0
        line += 0.35 if m["hook_second_person"] else 0.0
        line += 0.30 if m["hook_stakes"] else 0.0
        line += 0.15 if m["hook_specific"] or m["hook_question"] else 0.0
        line += 0.20 * _ramp(m["hook_words"], 22, 12)
        if m["hook_setup_opener"]:
            line *= 0.5
            notes.append("Hook opens with a setup word. Start on the moment itself.")
        parts.append(line)
        parts.append(line)  # the words count double
    hook = sum(parts) / len(parts)
    if m["first_sound_s"] is None:
        notes.append("No sound above the detection threshold. Check the mix.")
    elif m["first_sound_s"] > 0.5:
        notes.append(f"First sound lands at {m['first_sound_s']} s. Aim under 0.3 s.")
    if len((m.get("text_at_open") or "").split()) < 2 and m.get("caption_coverage") is not None:
        notes.append("No readable words on screen at 0.2 s. Put the hook text on frame 0.")
    if m["motion_first_1s"] < 0.006:
        notes.append("Almost nothing moves in the first second.")

    # PACE: a change of picture every 2 to 4 s, no frozen stretch, a length that fits the format.
    target = 12.0 if dur <= 15 else 28.0
    pace_parts = [
        _ramp(m["longest_shot_s"], 9.0, 3.5),
        _ramp(m["longest_still_s"], 2.5, 0.6),
        _ramp(abs(dur - target), 25.0, 6.0),
        _ramp(m["motion_all"], 0.002, 0.012),
    ]
    pace = sum(pace_parts) / len(pace_parts)
    if m["longest_shot_s"] > 5:
        notes.append(f"Longest shot runs {m['longest_shot_s']} s. Cut or move the camera by 4 s.")
    if m["longest_still_s"] > 1.2:
        notes.append(f"Picture is frozen for {m['longest_still_s']} s.")
    if dur > 45:
        notes.append(f"{dur:.0f} s exceeds the checklist target. Review the opening and pacing.")

    # SOUND OFF: sample visible words.
    if m.get("caption_coverage") is None:
        sound_off = 0.5
        notes.append("Captions not checked (OCR off or unavailable).")
    else:
        sound_off = _ramp(m["caption_coverage"], 0.2, 0.85)
        if m["caption_coverage"] < 0.6:
            notes.append(f"Readable words on screen in {m['caption_coverage']:.1%} of samples. Aim over 85%.")

    # AUDIO: present, not buried, no dead air.
    if not m["has_audio"]:
        audio = 0.0
        notes.append("No audio track.")
    else:
        audio = (_ramp(m["loudness_db"], -36.0, -20.0) + _ramp(m["longest_silence_s"], 2.0, 0.5)
                 + _ramp(m["onsets_per_s"], 0.3, 2.0)) / 3
        if m["longest_silence_s"] > 1.0:
            notes.append(f"Dead air for {m['longest_silence_s']} s.")

    # SHARE: does the post ask for the send or the comment, and does the ending loop.
    share_parts = [_ramp(m["loop_gap"], 0.30, 0.05)]
    if "caption_send_prompt" in m:
        share_parts += [1.0 if m["caption_send_prompt"] else 0.0,
                        1.0 if (m["caption_comment_word"] or m["caption_question"]) else 0.0,
                        _ramp(abs(m["caption_hashtags"] - 4), 8, 1)]
        if not m["caption_send_prompt"]:
            notes.append("Caption does not ask for the send in line one.")
    else:
        notes.append("No caption given, so share is scored on the loop only.")
    share = sum(share_parts) / len(share_parts)

    scores = {"hook": hook, "pace": pace, "sound_off": sound_off, "audio": audio, "share": share}
    return {k: round(v * 100) for k, v in scores.items()}, notes


def total(scores: dict, weights: dict) -> int:
    return round(sum(scores[k] * weights[k] for k in weights) / sum(weights.values()))


def grade(m: dict, *, weights: dict | None = None, basis: str = "custom checklist") -> dict:
    if weights is None:
        weights, basis = load_weights()
    scores, notes = sub_scores(m)
    return {"file": m["file"], "total": total(scores, weights), "scores": scores,
            "weights_basis": basis, "fix_first": notes[:5], "measured": m}
