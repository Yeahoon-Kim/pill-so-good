"""Narration recorded as one file per shot: submission/video/voice/<shot>.m4a (1..14; mp3 and wav work too).

Each file is trimmed to its speech plus a short lead-in and tail, so a shot's slot = its trimmed length. The phrase
starts inside the trimmed file are the cue times for the animated scenes (scripts/scenes/scenes.html).
"""
from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = Path(os.environ.get("VOICE_DIR") or ROOT / "submission" / "video" / "voice")
EXTS = (".m4a", ".mp3", ".wav", ".aac", ".mp4")
LEAD, TAIL = 0.30, 0.45          # seconds of silence kept before the first word and after the last
LEAD_BY_SHOT: dict[int, float] = {}   # a longer lead-in for a shot, if one ever needs it
NOISE, MIN_GAP = "-38dB", 0.25   # silencedetect settings for phrase pauses


def files() -> dict[int, Path]:
    got = {int(p.stem): p for p in VOICE.glob("*") if p.stem.isdigit() and p.suffix.lower() in EXTS}
    return dict(sorted(got.items()))


def _dur(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


@lru_cache(maxsize=None)
def timing(n: int) -> dict:
    """{'path', 'start', 'end', 'len', 'phrases': [phrase start times relative to the trimmed start]}"""
    path = files()[n]
    total = _dur(path)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", f"silencedetect=noise={NOISE}:d={MIN_GAP}",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    sil = list(zip(starts, ends))
    speech0 = next((e for s, e in sil if s <= 0.05), 0.0)                  # end of the leading silence
    speech1 = next((s for s, e in sil if e >= total - 0.05 and s > speech0), total)
    lead = LEAD_BY_SHOT.get(n, LEAD)
    start, end = speech0 - lead, min(total, speech1 + TAIL)       # start < 0: silence is padded in front
    phrases = [speech0] + [e for s, e in sil if speech0 < s and e < speech1]
    return {"path": path, "start": start, "end": end, "len": end - start,
            "phrases": [round(p - start, 3) for p in phrases]}


if __name__ == "__main__":
    tot = 0.0
    for n in files():
        t = timing(n)
        tot += t["len"]
        print(f"{n:>2} {t['len']:6.2f}s  phrases {t['phrases']}")
    print(f"total {tot:.1f}s")
