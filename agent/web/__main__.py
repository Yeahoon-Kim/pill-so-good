"""uv run python -m agent.web [--port 8765] [--model stub]  →  http://127.0.0.1:8765"""
from __future__ import annotations

import argparse
import sys

from .server import serve


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="영양제 비서 화면 (로컬)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default=None, help="실시간 모드 모델. stub = 키 없이(규칙 모델). 기본: AGENT_MODEL 또는 Haiku")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    httpd = serve(args.host, args.port, args.model)
    print(f"영양제 비서 화면: http://{args.host}:{args.port}  (끄기: Ctrl+C)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
