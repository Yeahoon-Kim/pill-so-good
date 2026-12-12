"""Explainer PDF from submission/explainer/index.html (A4, one <section class="pg"> per page).

    uv run --with playwright --with pypdf python scripts/build_explainer.py

Writes submission/explainer/설명서.pdf and submission/explainer/pages/pNN.png (for checking),
and fails if a page's content overflows its A4 box or the PDF page count differs from the sections.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "submission" / "explainer"


def main() -> int:
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader

    pages = DIR / "pages"
    pages.mkdir(exist_ok=True)
    for f in pages.glob("*.png"):
        f.unlink()
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1000, "height": 1200}, device_scale_factor=1.6)
        pg.goto((DIR / "index.html").as_uri())
        pg.wait_for_load_state("networkidle")
        pg.evaluate("document.fonts.ready")
        over = pg.evaluate("""[...document.querySelectorAll('.pg')].map((s,i)=>{
            const box=s.getBoundingClientRect(), foot=s.querySelector('.foot');
            const lim=(foot?foot.getBoundingClientRect().top:box.bottom)-2;
            let worst=0; for(const el of s.querySelectorAll('*')){ if(el.closest('.foot')||el.classList.contains('cv-bot'))continue;
              const r=el.getBoundingClientRect(); if(r.height&&r.bottom>lim) worst=Math.max(worst,r.bottom-lim);}
            return [i+1, Math.round(worst)];})""")
        n = len(over)
        for i, loc in enumerate(pg.locator(".pg").all(), 1):
            loc.screenshot(path=str(pages / f"p{i:02d}.png"))
        pg.emulate_media(media="print")
        pdf = DIR / "설명서.pdf"
        pg.pdf(path=str(pdf), format="A4", print_background=True, prefer_css_page_size=True)
        b.close()
    count = len(PdfReader(str(pdf)).pages)
    bad = [(i, px) for i, px in over if px > 0]
    print(f"sections {n}, pdf pages {count}, size {pdf.stat().st_size // 1024} KB")
    for i, px in bad:
        print(f"  page {i}: content runs {px}px into the footer / past the page")
    return 1 if bad or count != n else 0


if __name__ == "__main__":
    sys.exit(main())
