"""Build an offline test pattern with a known still and muted interval."""

import subprocess
from pathlib import Path


def make_clips(directory: Path):
    for clip in ["draft", "recut"]:
        interrupted = clip == "draft"
        picture = "testsrc2=s=270x480:r=30:d=4"
        sound = "0.2*sin(2*PI*440*t)"
        if interrupted:
            picture += ",drawbox=color=gray:t=fill:enable='gte(t,1)*lt(t,3)'"
            sound = f"if(gte(t,1)*lt(t,3),0,{sound})"
        subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-n", "-f", "lavfi", "-i", picture,
            "-f", "lavfi", "-i", f"aevalsrc='{sound}':s=16000:d=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(directory / f"{clip}.mov")
        ], check=True)
    clips = [{"id": name, "file": f"{name}.mov", "hook": "Your interview starts in 5 minutes.",
              "caption": "Send this to your friend. What would you do?"} for name in ["draft", "recut"]]
    profiles = {"mobile": {"max_silence_s": 0.5, "max_still_s": 1, "min_aspect": 0.55, "max_aspect": 0.58},
                "landscape": {"min_aspect": 1.7}}
    return {"project": "Synthetic delivery test", "baseline": "draft", "clips": clips, "profiles": profiles}
