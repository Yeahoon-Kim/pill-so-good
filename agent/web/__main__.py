"""uv run python -m agent.web [--port 8765] [--model stub]  →  http://127.0.0.1:8765"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from .server import serve


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="영양제 비서 화면 (로컬)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default=None, help="실시간 모드 모델. stub = 키 없이(규칙 모델). 기본: AGENT_MODEL 또는 Haiku")
    ap.add_argument("--public", action="store_true",
                    help="공개 체험판: 키 없는 stub만, 사진 읽기 끔, 방문자마다 따로 진행 (환경 변수 PILL_PUBLIC=1도 같음)")
    args = ap.parse_args(argv)
    public = args.public or os.getenv("PILL_PUBLIC") == "1"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    port = int(os.getenv("PORT") or args.port)
    out_root = Path(tempfile.gettempdir()) / "pill_runs" if public else None   # visitors' runs never land in runs/
    httpd = serve(args.host, port, args.model, out_root, public)
    print(f"영양제 비서 화면: http://{args.host}:{port}{' (공개 체험판)' if public else ''}  (끄기: Ctrl+C)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
