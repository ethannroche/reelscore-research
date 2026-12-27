"""Compare local edits under explicit, reusable editorial profiles."""

from __future__ import annotations

from pathlib import Path

from .features import measure
from .score import DEFAULT_WEIGHTS, grade
from .text import caption_features, hook_features

# Rule -> measurement name, unit range. A missing measurement never passes a rule.
LIMITS = {
    "min_total": ("total", 100),
    "min_duration_s": ("duration", 600),
    "max_duration_s": ("duration", 600),
    "min_width": ("width", 65536),
    "min_height": ("height", 65536),
    "min_aspect": ("aspect", 100),
    "max_aspect": ("aspect", 100),
    "min_caption_coverage": ("caption_coverage", 1),
    "max_first_sound_s": ("first_sound_s", 600),
    "max_silence_s": ("longest_silence_s", 600),
    "max_still_s": ("longest_still_s", 600),
    **{f"min_{k}": (k, 100) for k in DEFAULT_WEIGHTS},
}


def _fields(data, allowed, where):
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be an object")
    extra = set(data) - set(allowed)
    if extra:
        raise ValueError(f"{where}: unknown field(s) {', '.join(sorted(extra))}")


def _number(value, limit, key):
    if type(value) not in (float, int) or not 0 <= value <= limit:
        raise ValueError(f"{key} must be a number between 0 and {limit}")


def _validate(manifest: dict) -> None:
    _fields(manifest, {"clips", "profiles", "baseline", "project"}, "manifest")
    if "project" in manifest and (not isinstance(manifest["project"], str) or not manifest["project"].strip()):
        raise ValueError("project must be a nonempty string")
    clips, profiles = manifest.get("clips"), manifest.get("profiles")
    if not isinstance(clips, list) or not clips:
        raise ValueError("clips must be a nonempty list")
    ids = set()
    for i, clip in enumerate(clips):
        _fields(clip, {"id", "file", "hook", "caption"}, f"clips[{i}]")
        for field in ("id", "file", "hook", "caption"):
            value = clip.get(field, "")
            if not isinstance(value, str) or (field in ("id", "file") and not value.strip()):
                raise ValueError(f"clips[{i}].{field} must be a string, with a nonempty id and file")
        if clip["id"] in ids:
            raise ValueError(f"duplicate clip id: {clip['id']}")
        ids.add(clip["id"])
    if "baseline" in manifest and (not isinstance(manifest["baseline"], str) or manifest["baseline"] not in ids):
        raise ValueError("baseline must name a clip id")
    if not isinstance(profiles, dict) or not profiles:
        raise ValueError("profiles must be a nonempty object")
    for name, profile in profiles.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("profile names must be nonempty strings")
        _fields(profile, {*LIMITS, "weights"}, name)
        weights = profile.get("weights", DEFAULT_WEIGHTS)
        if not isinstance(weights, dict) or weights.keys() != DEFAULT_WEIGHTS.keys():
            raise ValueError(f"{name}: weights must specify exactly {', '.join(DEFAULT_WEIGHTS)}")
        for key, value in weights.items():
            _number(value, 100, f"{name}.weights.{key}")
        if not sum(weights.values()):
            raise ValueError(f"{name}: at least one weight must be positive")
        for key, (_, limit) in LIMITS.items():
            if key in profile:
                _number(profile[key], limit, f"{name}.{key}")
        for field in ("aspect", "duration_s"):
            if profile.get("min_" + field, 0) > profile.get("max_" + field, float("inf")):
                raise ValueError(f"{name}: invalid {field} range")


def _evaluate(clip_id: str, m: dict, profile: dict, weights: dict, basis: str) -> dict:
    result = grade(m, weights=weights, basis=basis)
    observed = {**m, **result["scores"], "total": result["total"]}
    if m["caption_coverage"] is None:
        observed["sound_off"] = None  # grade's neutral fallback cannot satisfy a required check
    violations = []
    for key, (field, _) in LIMITS.items():
        if key not in profile:
            continue
        value, limit = observed[field], profile[key]
        if value is None or (value < limit if key.startswith("min_") else value > limit):
            problem = {"rule": key, "actual": value, "limit": limit}
            if key in ("max_still_s", "max_silence_s"):
                spans = m["still_spans" if key == "max_still_s" else "silence_spans"]
                problem["spans"] = [s for s in spans if s["duration_s"] > limit]
            violations.append(problem)
    return {"id": clip_id, "file": m["file"], "total": result["total"], "scores": result["scores"],
            "passes": not violations, "violations": violations, "notes": result["fix_first"]}


def review(manifest: dict, *, base_dir: Path = Path("."), ocr: bool = False) -> dict:
    """Measure each distinct file once, scoring its variants against every profile."""
    _validate(manifest)
    cache, measured = {}, {}
    for clip in manifest["clips"]:
        path = (base_dir / clip["file"]).resolve()
        if not path.is_file():
            raise ValueError(f"{clip['id']}: expected a local file at {path}")
        if path not in cache:
            cache[path] = measure(str(path), ocr=ocr, max_seconds=600)
        m = cache[path].copy()
        if clip.get("hook", "").strip():
            m.update(hook_features(clip["hook"]))
        if clip.get("caption", "").strip():
            m.update(caption_features(clip["caption"]))
        measured[clip["id"]] = m

    profiles = {}
    baseline = manifest.get("baseline")
    for name, profile in manifest["profiles"].items():
        weights = profile.get("weights", DEFAULT_WEIGHTS)
        basis = "profile" if "weights" in profile else "priors"
        rows = [_evaluate(key, m, profile, weights, basis) for key, m in measured.items()]
        if baseline is not None:
            base = next(r for r in rows if r["id"] == baseline)
            for row in rows:
                row["delta"] = {"total": row["total"] - base["total"],
                                **{k: v - base["scores"][k] for k, v in row["scores"].items()}}
        rows.sort(key=lambda row: (not row["passes"], -row["total"]))
        profiles[name] = {
            "weights_basis": basis, "weights": dict(weights),
            "rules": {k: v for k, v in profile.items() if k != "weights"},
            "pick": rows[0]["id"] if rows[0]["passes"] else None, "ranking": rows,
        }
    return {"schema": 1, "project": manifest.get("project", "Short video review"),
            "baseline": baseline, "profiles": profiles, "measurements": measured}


def render(report: dict) -> str:
    lines = ["Editorial checklist only. Performance is unverified."]
    if report["baseline"] is not None:
        lines.append(f"Point changes vs {report['baseline']}")
    for name, profile in report["profiles"].items():
        lines.append(f"\n{name} | pick {profile['pick'] or '(none)'} | {profile['weights_basis']} weights")
        for row in profile["ranking"]:
            delta = f" ({row['delta']['total']:+d})" if "delta" in row else ""
            lines.append(f"  {'PASS' if row['passes'] else 'HOLD'}  {row['total']:3d}{delta}  {row['id']}")
            for v in row["violations"]:
                actual = v["actual"] if v["actual"] is not None else "unknown"
                lines.append(f"    {v['rule']} {v['limit']}, observed {actual}")
                for span in v.get("spans", []):
                    lines.append(f"      {span['start_s']:.2f} to {span['end_s']:.2f} s")
            for note in row["notes"]:
                lines.append(f"    - {note}")
    return "\n".join(lines)
