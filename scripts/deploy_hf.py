"""Stage the public demo for a Hugging Face Space and (optionally) build or upload it.

  uv run python scripts/deploy_hf.py --stage DIR             # tracked files (working copy) + deploy/hf/* at the root
  uv run python scripts/deploy_hf.py --stage DIR --head      # the HEAD commit instead of the working copy
  uv run --with huggingface_hub python scripts/deploy_hf.py --stage DIR --head --upload
      # needs HF_TOKEN (write) and HF_SPACE (e.g. user/pill-so-good) in .env; never puts the token in the Space

The Space gets only what git tracks (no .env, no runs/web_*_mine) plus deploy/hf/Dockerfile, README.md, .dockerignore.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "deploy" / "hf"


def stage(dst: Path, head: bool) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    if head:
        z = subprocess.run(["git", "archive", "--format=zip", "HEAD"], cwd=ROOT, check=True, capture_output=True).stdout
        zipfile.ZipFile(io.BytesIO(z)).extractall(dst)
    else:
        files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout.decode().split("\0")
        for f in filter(None, files):
            src = ROOT / f
            if src.is_file():
                (dst / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst / f)
    shutil.rmtree(dst / "deploy", ignore_errors=True)
    for f in OVERLAY.iterdir():
        shutil.copy2(f, dst / f.name)
    bad = [p for p in dst.rglob("*") if p.name == ".env" or "_mine" in p.as_posix()]
    if bad:
        raise SystemExit(f"refusing: private files staged {bad}")


def upload(dst: Path) -> None:
    from dotenv import load_dotenv
    from huggingface_hub import HfApi
    load_dotenv(ROOT / ".env")
    token, space = os.getenv("HF_TOKEN"), os.getenv("HF_SPACE")
    if not token or not space:
        raise SystemExit("HF_TOKEN and HF_SPACE are needed in .env")
    api = HfApi(token=token)
    api.create_repo(space, repo_type="space", space_sdk="docker", exist_ok=True)
    api.upload_folder(folder_path=str(dst), repo_id=space, repo_type="space", delete_patterns=["*"],
                      commit_message="Deploy " + subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                                               capture_output=True, text=True).stdout.strip())
    print(f"https://huggingface.co/spaces/{space}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, type=Path)
    ap.add_argument("--head", action="store_true")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()
    stage(a.stage, a.head)
    print("staged", a.stage, sum(1 for _ in a.stage.rglob("*")), "entries")
    if a.upload:
        upload(a.stage)
    return 0


if __name__ == "__main__":
    sys.exit(main())
