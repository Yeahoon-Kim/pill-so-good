"""From the recorded narration to the files to hand in, in one go.

    uv run --with playwright --with numpy python scripts/finish.py            # submission/video/voice/1..14 → final.mp4 → ZIP
    uv run --with playwright --with numpy python scripts/finish.py --zip-only # final.mp4 is already there: ZIP only

Steps: check that all 14 recordings are there → draw the animated scenes to their timing → put the video together
(a little faster if it would run past three minutes) → dist/PillSoGood_MLML.zip. The source in the ZIP is the last
commit (git archive), so commit first. Nothing is uploaded or submitted.
"""
from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VID = ROOT / "submission" / "video"
PDF = ROOT / "submission" / "explainer" / "설명서.pdf"
MEMO = ROOT / "submission" / "제출-메모.md"
REPO = "https://github.com/Yeahoon-Kim/pill-so-good"


def git(*a: str, raw: bool = False):
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8").strip()


def py(*a: str) -> None:
    if subprocess.run([sys.executable, *a], cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).returncode:
        raise SystemExit(f"멈춤: {a[0]} 실패")


def length(path: Path) -> str:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    s = round(float(out.strip()))
    if s > 180:
        raise SystemExit(f"영상이 3분을 넘습니다: {s}초")
    return f"{s // 60}:{s % 60:02d}"


def build_zip(video: Path, out: Path) -> None:
    dirty = [x for x in git("-c", "core.quotepath=false", "status", "--porcelain", "--untracked-files=no").splitlines()]
    if dirty:
        print("알림: 아직 commit하지 않은 파일은 ZIP의 source/에 들어가지 않습니다:\n  " + "\n  ".join(dirty))
    memo = MEMO.read_text(encoding="utf-8").split("```")[1].strip()
    pinned = re.search(r"고정 커밋 (\w+)", memo).group(1)
    mins = length(video)
    memo = re.sub(r"영상 \d:\d\d", f"영상 {mins}", memo)
    if len(memo) > 500:
        raise SystemExit(f"제출 메모가 500자를 넘습니다: {len(memo)}자")
    readme = f"""Pill so good - 팀 MLML (2026 LangChain Personal Agent Hackathon)

- 설명서_PillSoGood.pdf : 10쪽 설명서
- 영상_PillSoGood.mp4   : 시연 영상 {mins}
- source/               : 저장소 전체 ({REPO}, 고정 커밋 {pinned})
                          실행 방법은 source/README.md. API 키 없이 테스트와 시나리오 재생이 됩니다.
                          화면의 [실시간] > [내 정보로 시작]에서 자기 약·영양제를 직접 넣어 볼 수 있습니다.
"""
    src = zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", "HEAD", raw=True)))
    bad = [n for n in src.namelist() if re.search(r"(^|/)\.env$|_mine/|submission/video/", n)]
    if bad:
        raise SystemExit(f"제출하면 안 되는 파일이 있습니다: {bad[:5]}")
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in src.infolist():
            if not i.is_dir():
                z.writestr("pill-so-good/source/" + i.filename, src.read(i))
        z.write(video, "pill-so-good/영상_PillSoGood.mp4", zipfile.ZIP_STORED)
        z.write(PDF, "pill-so-good/설명서_PillSoGood.pdf")
        z.writestr("pill-so-good/먼저_읽어주세요.txt", "\ufeff" + readme)
    (out.parent / "제출-메모.txt").write_text(memo, encoding="utf-8")
    print(f"{out}: {out.stat().st_size / 1e6:.0f} MB, 영상 {mins}, source = {git('rev-parse', '--short', 'HEAD')}, "
          f"메모 {len(memo)}자 (dist/제출-메모.txt)")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip-only", action="store_true")
    ap.add_argument("--video", type=Path, default=VID / "final.mp4")
    ap.add_argument("--no-zip", action="store_true", help="only make the video")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "PillSoGood_MLML.zip")
    a = ap.parse_args()
    if not a.zip_only:
        sys.path.insert(0, str(ROOT / "scripts"))
        import voice
        missing = sorted(set(range(1, 15)) - set(voice.files()))
        if missing:
            raise SystemExit(f"녹음 파일이 없습니다: {missing} ({voice.VOICE})")
        py("scripts/render_scenes.py", "shots")
        spoken = min(177.0, sum(voice.timing(n)["len"] for n in voice.files()))      # same limit as make_video --fit
        py("scripts/make_bgm.py", f"{spoken:.1f}", str(VID / "bgm.wav"))
        py("scripts/make_video.py", "--voice", "--bgm", str(VID / "bgm.wav"), "--out", str(a.video.resolve()))
    if not a.no_zip:
        build_zip(a.video.resolve(), a.out.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
