"""The offline second-review brief must agree with the stored replay."""

import json
from pathlib import Path
import subprocess
import sys


def test_visual_replay_matches_archive_and_has_no_active_media():
    root = Path(__file__).resolve().parents[1]
    docs = root / "docs"
    html = subprocess.check_output([sys.executable, "-m", "scripts.look"], cwd=root).decode()
    assert html == (docs / "Second look.html").read_text(encoding="utf-8")
    assert not any(tag in html for tag in ("<script", "<video", "<audio", "<iframe", " src="))
    assert html.count("<figure ") == 2
    assert html.count('scope="col"') == 5
    source = json.loads((docs / "Momentum results.json").read_text(encoding="utf-8"))["same_day"]
    first = source["hits"]["recent_gain"]
    recovered = source["recent_minus"]["total_views"]["losses"]
    combined = first + recovered
    count = source["channels"]
    missing = source["partial_identification"]["unresolved_channels"]
    assert f"{first} of {count} · {100*first/count:.2f}%" in html
    assert f"{combined} of {count} · {100*combined/count:.2f}%" in html
    assert f"{recovered} to {recovered+missing} recoveries in 255" in html
    assert "18.82 to 42.75" in html and "14.71 to 44.12" in html
    assert "3 of those" in html
