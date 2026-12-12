"""Clean screenshots of the record view for the explainer PDF (no subtitles, no badges, no cursor).

    uv run --with playwright python scripts/explainer_shots.py            # starts its own stub server on --port
    uv run --with playwright python scripts/explainer_shots.py --full     # whole-window shots only (to pick crops)

The record view needs no API key: it reads runs/demo_haiku_x2/run2 (real Haiku run) and shows each step as it happened.
Output: submission/explainer/img/<name>.png
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from record_shots import start_server  # noqa: E402  (same server start as the video)

IMG = ROOT / "submission" / "explainer" / "img"

# name, query, element selector (None = whole window), viewport
CARD = "#feed .step.sel"   # the selected step in the user's phone feed: what the user saw at that moment
SHOTS = [(f"card_{k.replace('>', '_')}", f"step={k}", CARD, (1280, 2400)) for k in
         ["R0", "L1", "D03-0630", "T1", "M1", "W1", "W1-no", "W2", "HS1", "C1", "C1-end", "FE1", "L26>stock_low", "M2"]]
SHOTS += [("right_L1", "step=L1", "#right", (1280, 2400)), ("right_T1", "step=T1", "#right", (1280, 1400)),
          ("full_L1", "step=L1", None, (1280, 860))]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8779)
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args(argv)
    from playwright.sync_api import sync_playwright

    IMG.mkdir(parents=True, exist_ok=True)
    proc = start_server(args.port, "stub")
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            for name, q, sel, (w, h) in SHOTS:
                if args.full and sel:
                    sel, name = None, "full_" + name
                pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
                pg.goto(f"http://127.0.0.1:{args.port}/?{q}")
                pg.wait_for_timeout(1500)
                pg.add_style_tag(content="#__cur{display:none!important}")
                out = IMG / f"{name}.png"
                (pg.locator(sel).first.screenshot(path=str(out)) if sel else pg.screenshot(path=str(out)))
                print("wrote", out.relative_to(ROOT))
                pg.close()
            b.close()
    finally:
        proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
