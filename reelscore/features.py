"""Measure a short vertical video. Every number here is measured from the file, never guessed."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

GRID_W, GRID_H, FPS = 54, 96, 10  # small grey frames, ten per second


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, check=False)


def probe(path: str) -> dict:
    out = _run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                "-protocol_whitelist", "file", "-i", path])
    if out.returncode != 0:
        raise ValueError(f"ffprobe could not read {path}: {out.stderr.decode()[:200]}")
    info = json.loads(out.stdout)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise ValueError(f"{path} has no video stream")
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    duration = float(video.get("duration") or info["format"].get("duration") or 0)
    w, h = int(video["width"]), int(video["height"])
    if not math.isfinite(duration) or duration <= 0 or min(w, h) <= 0:
        raise ValueError(f"unknown duration or dimensions for {path}")
    rotation = next((s["rotation"] for s in video.get("side_data_list", []) if "rotation" in s), 0)
    if abs(rotation) % 180 == 90:
        w, h = h, w
    return {
        "duration": duration,
        "width": w,
        "height": h,
        "has_audio": audio is not None,
        "audio_offset_s": (float(audio.get("start_time") or 0) - float(video.get("start_time") or 0)
                           if audio else 0.0),
    }


def frames(path: str, max_seconds: int | None = None) -> np.ndarray:
    """Grey frames, shape (n, GRID_H, GRID_W), values 0..1."""
    out = _run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-protocol_whitelist", "file",
                "-i", path, "-map", "0:v:0", *(["-t", str(max_seconds)] if max_seconds else []), "-vf",
                f"fps={FPS},scale={GRID_W}:{GRID_H},format=gray", "-f", "rawvideo", "-"])
    if out.returncode:
        raise ValueError(f"could not decode video in {path}")
    raw = np.frombuffer(out.stdout, dtype=np.uint8)
    n = raw.size // (GRID_W * GRID_H)
    if n == 0:
        raise ValueError(f"no frames decoded from {path}")
    return raw[: n * GRID_W * GRID_H].reshape(n, GRID_H, GRID_W).astype(np.float32) / 255.0


def audio(path: str, rate: int = 16000, max_seconds: int | None = None) -> np.ndarray:
    out = _run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-protocol_whitelist", "file",
                "-i", path, "-map", "0:a:0", *(["-t", str(max_seconds)] if max_seconds else []),
                "-ac", "1", "-ar", str(rate),
                "-f", "s16le", "-"])
    if out.returncode or not out.stdout:
        raise ValueError(f"could not decode audio in {path}")
    return np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _spans(mask: np.ndarray, frequency: int) -> list[dict]:
    """Half-open intervals of consecutive true samples, in seconds."""
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return [{"start_s": int(a) / frequency, "end_s": int(b) / frequency,
             "duration_s": int(b - a) / frequency} for a, b in edges.reshape(-1, 2)]


def visual_features(fr: np.ndarray, duration: float) -> dict:
    diff = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2)) if len(fr) > 1 else np.zeros(0)
    t = (np.arange(len(diff)) + 1) / FPS
    cut_level = 0.08  # a hard change of scene moves the mean grey level this much
    move_level = 0.004  # below this the picture is effectively frozen
    cuts = t[diff > cut_level]
    # merge cuts closer than 0.3 s (a wipe is one change, not three)
    merged: list[float] = []
    for c in cuts:
        if not merged or c - merged[-1] > 0.3:
            merged.append(float(c))
    changes = [0.0] + merged + [duration]
    gaps = np.diff(changes)
    still = _spans(diff < move_level, FPS)
    first3 = diff[t <= 3.0]
    first1 = diff[t <= 1.0]
    # loop: how close the last frame is to the first
    loop_gap = float(np.abs(fr[-1] - fr[0]).mean())
    return {
        "cuts": len(merged),
        "cuts_per_10s": round(len(merged) / max(duration, 0.1) * 10, 2),
        "longest_shot_s": round(float(gaps.max()), 2),
        "first_change_s": round(merged[0], 2) if merged else None,
        "motion_first_1s": round(float(first1.mean()) if first1.size else 0.0, 4),
        "motion_first_3s": round(float(first3.mean()) if first3.size else 0.0, 4),
        "motion_all": round(float(diff.mean()) if diff.size else 0.0, 4),
        "longest_still_s": max((s["duration_s"] for s in still), default=0.0),
        "still_spans": still,
        "first_frame_contrast": round(float(fr[0].std()), 4),
        "loop_gap": round(loop_gap, 4),
    }


def audio_features(x: np.ndarray, duration: float, rate: int = 16000) -> dict:
    if x.size == 0:
        return {"has_audio": False, "first_sound_s": None, "silence_share": 1.0,
                "longest_silence_s": round(duration, 2), "loudness_db": None, "onsets_per_s": 0.0,
                "silence_spans": [{"start_s": 0.0, "end_s": duration, "duration_s": duration}]}
    hop = rate // 50  # 20 ms
    # Count uncovered video time at the end as silence. Ignore encoder padding.
    n = max(1, int(duration * 50))
    x = x[:n * hop]
    if x.size < n * hop:
        x = np.pad(x, (0, n * hop - x.size))
    rms = np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    loud = db > -40.0
    first = int(np.argmax(loud)) if loud.any() else None
    silence = _spans(~loud, 50)
    # onsets: frames that jump 9 dB above the last 100 ms
    prev = np.convolve(db, np.ones(5) / 5, mode="full")[: len(db)]
    onsets = int(((db[5:] - prev[4:-1]) > 9).sum()) if len(db) > 6 else 0
    return {
        "has_audio": True,
        "first_sound_s": round(first / 50, 2) if first is not None else None,
        "silence_share": round(float(1 - loud.mean()), 3),
        "longest_silence_s": max((s["duration_s"] for s in silence), default=0.0),
        "silence_spans": silence,
        "loudness_db": round(float(20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)), 1),
        "onsets_per_s": round(onsets / max(duration, 0.1), 2),
    }


def text_on_screen(path: str, at: float) -> str:
    """Words burned into the frame at a time, read with tesseract. Empty string if none or no OCR."""
    with tempfile.TemporaryDirectory() as tmp:
        png = str(Path(tmp) / "f.png")
        _run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{at:.2f}", "-protocol_whitelist", "file",
              "-i", path, "-frames:v", "1", png])
        if not Path(png).exists():
            return ""
        out = _run(["tesseract", png, "-", "--psm", "11"])
        if out.returncode != 0:
            return ""
        words = re.findall(r"[A-Za-z0-9$%#!?':.,-]{2,}", out.stdout.decode(errors="ignore"))
        return " ".join(words)


def caption_coverage(path: str, duration: float, samples: int = 8) -> dict:
    """Share of sampled moments that carry readable words, for the viewer with sound off."""
    times = [duration * (i + 0.5) / samples for i in range(samples)]
    hits = sum(1 for t in times if len(text_on_screen(path, t).split()) >= 2)
    opening = text_on_screen(path, 0.2)
    return {"caption_coverage": round(hits / samples, 2), "text_at_open": opening[:120]}


def measure(path: str, ocr: bool = True, *, max_seconds: int | None = None) -> dict:
    path = str(Path(path).resolve(strict=True))
    meta = probe(path)
    if max_seconds is not None and meta["duration"] > max_seconds:
        raise ValueError(f"{path} exceeds the {max_seconds} s review limit")
    fr = frames(path, max_seconds)
    out = {"file": Path(path).name, **meta,
           "aspect": round(meta["width"] / meta["height"], 3)}
    out.update(visual_features(fr, meta["duration"]))
    samples = audio(path, max_seconds=max_seconds) if meta["has_audio"] else np.zeros(0)
    offset = round(meta["audio_offset_s"] * 16000)
    if offset > 0:
        samples = np.pad(samples, (min(offset, round(meta["duration"] * 16000)), 0))
    elif offset < 0:
        samples = samples[-offset:]
    out.update(audio_features(samples, meta["duration"]))
    if ocr and shutil.which("tesseract"):
        out.update(caption_coverage(path, meta["duration"]))
    else:
        out.update({"caption_coverage": None, "text_at_open": ""})
    return out
