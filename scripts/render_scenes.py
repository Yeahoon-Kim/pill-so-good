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


# scene -> (output clip in submission/video/shots, voice shot, words where its moments start). A moment's time is the
# word's place in the narration text, moved to the nearest phrase start heard in the recording.
SHOT_SCENES = {
    "intro": ("01_intro.mp4", 1, ["여기", "매일 아침", "이번 달부터", "갑상선 약은", "시간을 띄워야", "루틴을", "A씨는 생각"]),
    "title": ("02_title.mp4", 2, ["나이가", "Pill so good은", "무엇을 먹었고", "어떤 제안을", "꼭 필요할"]),
    "arch": ("03_arch.mp4", 3, ["복용 알림", "새 처방과", "공식 자료로", "사용자가 승인"]),
    "numbers": ("12a_numbers.mp4", 12, ["오경보는", "점검 결과를", "Pill so good은"]),   # LangSmith clips take the rest
    "end": ("13_end.mp4", 13, ["약이 바뀔", "여러분의"]),
}
NUMBERS_END = "판단부터"          # the numbers scene ends where the LangSmith sentence starts
NUMBERS_HOLD = 2.5               # ...or this long after "Pill so good은 0번", so the LangSmith clips get more time
SNAP = 1.2


def moments(text: str, t: dict, words: list[str]) -> list[float]:
    plain = lambda x: len("".join(x.split()))
    first, last = t["phrases"][0], t["len"] - 0.45
    out = []
    for w in words:
        if w not in text:
            raise SystemExit(f"대본에 '{w}'가 없어 장면 시각을 정할 수 없습니다")
        at = first + (last - first) * plain(text[:text.index(w)]) / plain(text)
        near = min(t["phrases"], key=lambda p: abs(p - at))
        out.append(near if abs(near - at) <= SNAP else at)
    return out


def render_shots(names: list[str]) -> None:
    from concurrent.futures import ThreadPoolExecutor
    sys.path.insert(0, str(ROOT / "scripts"))
    import make_video
    import voice
    _, narr = make_video.read_script()
    out_dir = ROOT / "submission" / "video" / "shots"
    jobs = []
    for name in names or list(SHOT_SCENES):
        clip, shot, words = SHOT_SCENES[name]
        t = voice.timing(shot)
        cues = moments(narr[shot], t, words) if words else t["phrases"]
        dur = min(moments(narr[shot], t, [NUMBERS_END])[0], cues[-1] + NUMBERS_HOLD) if name == "numbers" else t["len"]
        jobs.append((name, dur, cues, out_dir / clip))

    def one(job):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            render_mp4(pw, *job)
        return f"{job[3].name}: {job[1]:.2f}s, cues {[round(c, 2) for c in job[2]]}"

    with ThreadPoolExecutor(max_workers=2) as ex:
        for line in ex.map(one, jobs):
            print(line, flush=True)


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
