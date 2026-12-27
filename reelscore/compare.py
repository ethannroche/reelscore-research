"""Compare local grades with user-provided Higgsfield analysisJson exports.

Match each <clip>.json with a graded <clip>.mp4 by filename. No uploads or API calls.
Rank agreement measures whether the tools order the same clips similarly.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .calibrate import spearman


def higgsfield(path: Path) -> dict:
    a = json.loads(path.read_text())
    s = a["scores"]
    return {"hf_overall": s["overall_score"], "hf_hook": s["hook_score"], "hf_viral": s["viral_potential"],
            "hf_engagement": s["brain_engagement"], "hf_sustain": s["sustain"], "hf_peak_second": s["peak_second"],
            "hf_seconds": a["duration_seconds"]}


def table(ours_json: Path, hf_dir: Path) -> list[dict]:
    ours = {r["file"]: r for r in json.loads(ours_json.read_text())}
    rows = []
    for f in sorted(hf_dir.glob("*.json")):
        name = f.stem + ".mp4"
        if name in ours:
            rows.append({"file": name, "ours_total": ours[name]["total"], "ours_hook": ours[name]["scores"]["hook"],
                         **higgsfield(f)})
    return rows


def agreement(rows: list[dict]) -> dict:
    if len(rows) < 5:
        return {"videos": len(rows), "note": "under 5 videos: rank agreement is not meaningful yet"}
    g = lambda k: np.array([r[k] for r in rows], dtype=float)
    return {"videos": len(rows), "rank_corr_total_vs_hf_overall": round(spearman(g("ours_total"), g("hf_overall")), 2),
            "rank_corr_hook_vs_hf_hook": round(spearman(g("ours_hook"), g("hf_hook")), 2)}
