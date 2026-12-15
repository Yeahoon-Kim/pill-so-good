"""Render animated scenes (scripts/scenes/scenes.html) to PNG previews or an mp4.

    uv run --with playwright python scripts/render_scenes.py preview intro 20 0.2,2.2,3.5,5,7,9,11 1,4,8,12,16,19 out_dir
    uv run --with playwright python scripts/render_scenes.py shots [names]   # every scene, timed to voice/<shot>.m4a
    (the scene is a pure function of time, so frames are exact and repeatable)
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "scripts" / "scenes" / "scenes.html"
W, H, FPS = 1920, 1080, 30


def open_page(pw, scene: str, dur: float, cues: list[float]):
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": W, "height": H})
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    q = f"scene={scene}&d={dur}&cues={','.join(f'{c:.3f}' for c in cues)}"
    page.goto(HTML.as_uri() + "?" + q)
    page.wait_for_function("window.ready === true", timeout=10000)
    return browser, page, errs


def render_mp4(pw, scene: str, dur: float, cues: list[float], out: Path) -> None:
    browser, page, errs = open_page(pw, scene, dur, cues)
    n = max(1, round(dur * FPS))
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
                           str(out)], stdin=subprocess.PIPE)
    for i in range(n):
        page.evaluate(f"setT({i / FPS})")
        ff.stdin.write(page.screenshot(type="jpeg", quality=93))
    ff.stdin.close()
    ff.wait()
    browser.close()
    if errs:
        print("page errors:", errs[:3])


# scene -> (output clip in submission/video/shots, voice shot, how much of that shot it fills)
SHOT_SCENES = {
    "intro": ("01_intro.mp4", 1, None),
    "title": ("02_title.mp4", 2, None),
    "arch": ("03_arch.mp4", 3, None),
    "numbers": ("12a_numbers.mp4", 12, 11.8),     # then the LangSmith clips 12b/12c take the rest of shot 12
    "end": ("13_end.mp4", 13, None),
    "personal": ("14_personal.mp4", 14, None),   # life rhythm + digest; plays between shots 11 and 12 (make_video ORDER)
}


def render_shots(names: list[str]) -> None:
    from playwright.sync_api import sync_playwright
    sys.path.insert(0, str(ROOT / "scripts"))
    import voice
    out_dir = ROOT / "submission" / "video" / "shots"
    with sync_playwright() as pw:
        for name in names or list(SHOT_SCENES):
            clip, shot, upto = SHOT_SCENES[name]
            t = voice.timing(shot)
            dur = upto or t["len"]
            cues = [c for c in t["phrases"] if c < dur]
            render_mp4(pw, name, dur, cues, out_dir / clip)
            print(f"{clip}: {dur:.2f}s, cues {cues}")


def main() -> int:
    if sys.argv[1] == "shots":
        render_shots(sys.argv[2:])
        return 0
    from playwright.sync_api import sync_playwright
    mode, scene, dur = sys.argv[1], sys.argv[2], float(sys.argv[3])
    cues = [float(x) for x in sys.argv[4].split(",") if x] if len(sys.argv) > 4 else []
    with sync_playwright() as pw:
        if mode == "preview":
            times = [float(x) for x in sys.argv[5].split(",")]
            out = Path(sys.argv[6]); out.mkdir(parents=True, exist_ok=True)
            browser, page, errs = open_page(pw, scene, dur, cues)
            for t in times:
                page.evaluate(f"setT({t})")
                page.screenshot(path=str(out / f"{scene}_{t:05.2f}.png"))
            browser.close()
            print("errors:", errs[:5])
        else:
            render_mp4(pw, scene, dur, cues, Path(sys.argv[5]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
