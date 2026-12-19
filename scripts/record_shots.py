"""Record the demo-video shots from the REAL running web screen (submission/영상-대본.md, 6안).

    uv run --with playwright python scripts/record_shots.py --start-server            # all: take A, take B, cards
    uv run --with playwright python scripts/record_shots.py --start-server --only A   # A | B | cards
    (once: uv run --with playwright playwright install chromium)

Two live takes on one server (each [새로 시작] is a fresh session; off-camera steps go straight to the HTTP API):
  take A  every fixture event via [다음 이벤트], decisions exactly as fixtures/scenario_demo.json  → shots 04 05 06 08a 08b 11a 11b
          (scorable afterwards with eval.compare: the run folder is printed)
  take B  typed / photographed inputs the fixture cannot drive → shots 07 (product search), 09 (label photo), 10 (undo)
          The fixture's own M1 / HS1 then arrive as duplicates off-camera (quietly skipped); this take is not scored.
Cards (01 02 03 12 13 and the LangSmith placeholder) are plain HTML rendered to PNG.

Output: submission/video/shots/NN_name.webm + NN_name.json (ready offset, agent-wait spans for make_video),
        submission/video/cards/*.png, submission/video/shots/takes.json (run folders, cost).
The 개발 정보 panel stays closed; no terminal or .env is ever on screen.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "submission" / "video"
SHOTS = OUT / "shots"
CARDS = OUT / "cards"
FIXTURE = ROOT / "fixtures" / "scenario_demo.json"
HONGSAM = ROOT / "fixtures" / "images" / "mock_label_hongsam_mild.png"
SYNTHROID = ROOT / "fixtures" / "images" / "mock_rx_bag_synthroid.png"
MODEL = "anthropic:claude-haiku-5-5"
# Playwright records CSS pixels (deviceScaleFactor is not in the video). The phone-first layout (12/16) is designed for
# 1920x1080 itself, so no zoom (the old layout was laid out at 1280x720 and drawn with CSS zoom 1.5).
ZOOM = 1.0
VIEW = {"width": 1920, "height": 1080}

# the page gives every browser tab its own session; here all shots and the off-camera steps share one
SID = "recordshots0000000000000000000000"
CURSOR_JS = """try { sessionStorage.setItem("pill-sid", "__SID__"); } catch (e) {}
const ZOOM = __ZOOM__;
(() => {
  const add = () => {
    document.body.style.zoom = String(ZOOM);          // 1280x720 layout, drawn at 1920x1080
    if (document.getElementById('__cur')) return;
    const c = document.createElement('div'); c.id = '__cur';
    c.style.cssText = 'position:fixed;left:-60px;top:-60px;width:26px;height:26px;margin:-13px 0 0 -13px;border-radius:50%;' +
      'background:rgba(255,110,20,.28);border:2.5px solid rgba(230,90,0,.95);pointer-events:none;z-index:2147483647;' +
      'transition:transform .12s ease;box-shadow:0 0 0 2px rgba(255,255,255,.7)';
    document.documentElement.appendChild(c);
    document.addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
    document.addEventListener('mousedown', (e) => {
      c.style.transform = 'scale(.7)';
      const r = document.createElement('div');
      r.style.cssText = `position:fixed;left:${e.clientX}px;top:${e.clientY}px;width:16px;height:16px;margin:-8px 0 0 -8px;` +
        'border-radius:50%;border:3px solid rgba(230,90,0,.9);pointer-events:none;z-index:2147483646;transition:all .5s ease-out';
      document.documentElement.appendChild(r);
      requestAnimationFrame(() => { r.style.transform = 'scale(4)'; r.style.opacity = '0'; });
      setTimeout(() => r.remove(), 600);
    }, true);
    document.addEventListener('mouseup', () => { c.style.transform = ''; }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
""".replace("__ZOOM__", str(ZOOM)).replace("__SID__", SID)


# --- HTTP (off-camera steps) ---------------------------------------------------------------------------------------

class Api:
    def __init__(self, base: str):
        self.base = base

    def get(self, path: str) -> dict:
        req = urllib.request.Request(self.base + path, headers={"X-Session": SID})
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)

    def post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Session": SID})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: {e.code} {e.read().decode('utf-8', 'replace')[:300]}") from None


def fixture_answers() -> dict[str, dict]:
    """origin event id → the fixture's user_decision (decisions, reject_message): the simulated user's answers."""
    events = json.loads(FIXTURE.read_text(encoding="utf-8"))["tracks"][0]["events"]
    out, last = {}, None
    for e in events:
        if e["type"] == "user_decision":
            out[last] = {"decisions": e["decisions"], "message": e.get("reject_message")}
        else:
            last = e["id"]
    return out


ANSWERS = fixture_answers()


def answer_pending(api: Api, view: dict, origin: str | None) -> dict:
    """Answer every interrupt on screen the way the fixture does (confirm_item: the first candidate)."""
    for _ in range(6):
        p = view.get("pending")
        if not p:
            return view
        acts = [a for a in p["actions"] if not a.get("blocked")]
        if acts and all(a["tool"] == "confirm_item" for a in acts):
            c = (acts[0].get("candidates") or [{}])[0]
            view = api.post("/api/live/decide", {"decisions": {"confirm_item": "approve"},
                                                 "choice": c.get("item_seq") or c.get("report_no")})
            continue
        ans = ANSWERS.get(origin or "", {"decisions": {"*": "approve"}, "message": None})
        dec = {a["tool"]: ans["decisions"].get(a["tool"], ans["decisions"].get("*", "approve"))
               for a in acts if a["tool"] != "confirm_item"}
        view = api.post("/api/live/decide", {"decisions": dec, "message": ans.get("message")})
    return view


def advance_to(api: Api, target: str | None) -> dict:
    """Off-camera: [다음 이벤트] until the next fixture event is `target` (None = to the end)."""
    view = api.get("/api/live/view")
    while view.get("next_event") and view["next_event"]["id"] != target:
        eid = view["next_event"]["id"]
        view = api.post("/api/live/next", {})
        view = answer_pending(api, view, eid)
        print(f"   · {eid}", flush=True)
    return view


# --- browser shots -------------------------------------------------------------------------------------------------

class Shot:
    """One browser context = one webm. Logs the agent-wait spans so make_video can shorten them."""

    def __init__(self, browser, base: str, name: str):
        self.name = name
        self.ctx = browser.new_context(viewport=VIEW, locale="ko-KR", record_video_dir=str(SHOTS / "_raw"),
                                       record_video_size=VIEW)
        self.ctx.add_init_script(CURSOR_JS)
        self.page = self.ctx.new_page()
        self.t0 = time.monotonic()
        self.waits: list[list[float]] = []
        self.marks: dict[str, float] = {}
        self.page.goto(base + "/?mode=live")
        self.page.wait_for_selector("#livebar #step")
        if name != "04_start_check":          # a session is running: wait until the page shows it
            self.page.wait_for_selector("#step:not([disabled])", timeout=30000)
        self.page.wait_for_timeout(600)
        self.page.mouse.move(960, 600)
        self.marks["ready"] = self.now()

    def now(self) -> float:
        return round(time.monotonic() - self.t0, 2)

    def pause(self, s: float) -> None:
        self.page.wait_for_timeout(int(s * 1000))

    def move_to(self, loc, settle: float = 0.25) -> None:
        loc.scroll_into_view_if_needed()
        self.pause(0.15)
        b = loc.bounding_box()
        self.page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=22)
        self.pause(settle)

    def click(self, sel_or_loc, settle: float = 0.3) -> None:
        loc = self.page.locator(sel_or_loc).first if isinstance(sel_or_loc, str) else sel_or_loc
        self.move_to(loc, settle)
        self.page.mouse.down()
        self.page.mouse.up()

    def act(self, what, api_path: str, timeout: float = 240) -> None:
        """Click something that POSTs to the live API and wait (span logged) until the screen has the answer."""
        s = self.now()
        with self.page.expect_response(lambda r: api_path in r.url and r.request.method == "POST",
                                       timeout=timeout * 1000):
            what()
        self.page.wait_for_timeout(350)
        e = self.now()
        if e - s > 2.0:
            self.waits.append([s, e])
        print(f"   {self.name}: {api_path} {e - s:.1f}s", flush=True)

    def next_event(self) -> None:
        self.page.wait_for_selector("#step:not([disabled])", timeout=30000)      # off until the view has loaded
        self.act(lambda: self.click("#step"), "/api/live/next")

    def show(self, sel: str, block: str = "center", wait: float = 0.9) -> None:
        self.page.evaluate("([s, b]) => { const el = [...document.querySelectorAll(s)].pop(); "
                           "if (el) el.scrollIntoView({behavior: 'smooth', block: b}); }", [sel, block])
        self.pause(wait)

    def spotlight(self, sel: str, secs: float = 1.8) -> None:
        """Dim everything but the last element matching `sel` for a moment, so a viewer sees where to look."""
        ok = self.page.evaluate("""(s) => {
          const el = [...document.querySelectorAll(s)].pop(); if (!el) return false;
          const r = el.getBoundingClientRect(), top = Math.max(8, r.top - 8), bot = Math.min(innerHeight - 8, r.bottom + 8);
          if (bot - top < 20) return false;
          const d = document.createElement('div'); d.id = '__spot';
          d.style.cssText = `position:fixed;left:${r.left - 8}px;top:${top}px;width:${r.width + 16}px;height:${bot - top}px;` +
            'border-radius:18px;box-shadow:0 0 0 4px #f0a020,0 0 0 4000px rgba(15,25,22,.5);pointer-events:none;' +
            'z-index:2147483640;opacity:0;transition:opacity .3s ease';
          document.documentElement.appendChild(d); requestAnimationFrame(() => { d.style.opacity = '1'; }); return true; }""", sel)
        if ok:
            self.pause(secs)
            self.page.evaluate("() => { const d = document.getElementById('__spot'); if (d) { d.style.opacity = '0'; "
                               "setTimeout(() => d.remove(), 320); } }")
            self.pause(0.35)

    def approve_all(self) -> None:
        self.act(lambda: self.click("#all-ok"), "/api/live/decide")

    def close(self) -> None:
        self.marks["end"] = self.now()
        video = self.page.video
        self.ctx.close()
        src = Path(video.path())
        dst = SHOTS / f"{self.name}.webm"
        shutil.move(str(src), dst)
        (SHOTS / f"{self.name}.json").write_text(json.dumps(
            {"name": self.name, "ready": self.marks["ready"], "waits": self.waits, "marks": self.marks},
            ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"   saved {dst.relative_to(ROOT)}", flush=True)


def wait_card(sh: Shot) -> None:
    sh.page.wait_for_selector(".ask", timeout=10000)


# --- take A: the fixture story -------------------------------------------------------------------------------------

def take_a(browser, api: Api, base: str) -> dict:
    print("take A", flush=True)
    # 04 start check R0
    sh = Shot(browser, base, "04_start_check")
    sh.pause(0.8)
    sh.act(lambda: sh.click("#start"), "/api/live/start")
    sh.pause(1.0)
    sh.next_event()
    wait_card(sh)
    sh.show(".ask .act-l", "center", 0.8)
    sh.spotlight(".ask", 2.2)
    sh.show(".ask-f", "end", 1.0)
    sh.approve_all()
    sh.pause(2.0)
    sh.close()

    # 05 thyroid prescription L1
    sh = Shot(browser, base, "05_prescription")
    sh.pause(0.6)
    sh.next_event()
    wait_card(sh)
    sh.show(".ask", "start", 2.5)
    sh.show(".ask .act:nth-of-type(3)", "center", 2.2)
    sh.show(".ask-f", "end", 1.5)
    sh.approve_all()
    sh.pause(2.2)
    sh.close()
    view = api.get("/api/live/view")
    if view.get("pending"):
        answer_pending(api, view, "L1")

    # 06 reminder, taken, early taken → no reminder (D02-0630 … D03-0630, all rule gate)
    sh = Shot(browser, base, "06_taken_skip")
    sh.pause(0.4)
    for i in range(6):
        sh.next_event()
        sh.pause(0.5 if i < 5 else 2.2)
    sh.close()

    # 08a warfarin: decline the rest proposal, approve the warning
    advance_to(api, "W1")
    sh = Shot(browser, base, "08a_warfarin")
    sh.pause(0.5)
    sh.next_event()
    wait_card(sh)
    sh.show(".ask", "start", 0.8)
    sh.spotlight(".ask", 1.8)
    msg = ANSWERS["W1"]["message"]
    sh.show(".ask-f", "end", 0.6)
    sh.click("#rej-msg")
    sh.page.locator("#rej-msg").press_sequentially(msg, delay=45)
    sh.pause(0.6)
    keys = [b.get_attribute("data-key") for b in sh.page.locator(".ask .choice button[data-c=approve]").all()]
    order = sorted(keys, key=lambda k: not k.startswith("pause_supplement#"))   # the decline first, the last click sends
    for k in order:
        t = k.split("#")[0]
        c = ANSWERS["W1"]["decisions"].get(t, ANSWERS["W1"]["decisions"].get("*", "approve"))
        btn = sh.page.locator(f'.ask .choice button[data-key="{k}"][data-c="{c}"]')
        if k == order[-1]:
            sh.act(lambda b=btn: sh.click(b), "/api/live/decide")
        else:
            sh.click(btn)
            sh.pause(0.6)
    sh.pause(2.2)
    sh.close()
    view = api.get("/api/live/view")
    if view.get("pending"):
        answer_pending(api, view, "W1")

    # 08b the same warfarin again (W2): quiet
    advance_to(api, "W2")
    sh = Shot(browser, base, "08b_warfarin_again")
    sh.pause(0.5)
    sh.next_event()
    sh.pause(2.6)
    sh.close()

    # 11a another iron (FE1): 참고 line on the card, no separate notice (경고만)
    advance_to(api, "FE1")
    sh = Shot(browser, base, "11a_iron_info")
    sh.pause(0.4)
    sh.next_event()
    wait_card(sh)
    sh.show(".ask", "start", 1.2)
    sh.show(".ask .act", "center", 0.8)
    sh.spotlight(".ask .act", 2.4)
    sh.show(".ask-f", "end", 0.6)
    sh.approve_all()
    sh.pause(1.2)
    sh.close()
    view = api.get("/api/live/view")
    if view.get("pending"):
        answer_pending(api, view, "FE1")

    # 11b thyroid medicine running low (L26 → stock_low): refill notice
    advance_to(api, "L26")
    sh = Shot(browser, base, "11b_refill")
    sh.pause(0.4)
    sh.next_event()
    if sh.page.locator("#all-ok").count():
        sh.show(".ask", "start", 2.4)
        sh.approve_all()
    sh.pause(2.2)
    sh.close()
    view = api.get("/api/live/view")
    if view.get("pending"):
        answer_pending(api, view, "L26")

    view = advance_to(api, None)
    # whole screen at the end of the story, for shot 02
    pg = browser.new_page(viewport=VIEW)
    pg.add_init_script(CURSOR_JS)
    pg.goto(base + "/?mode=live")
    pg.wait_for_selector("#livebar #step")
    pg.wait_for_timeout(1200)
    pg.screenshot(path=str(CARDS / "02b_screen.png"))
    pg.close()
    return {"run": view["run_dir"], "cost": view.get("cost"), "tokens": view.get("tokens")}


# --- take B: typed / photo inputs and undo --------------------------------------------------------------------------

def take_b(browser, api: Api, base: str) -> dict:
    print("take B", flush=True)
    view = api.post("/api/live/start", {"track": "demo"})
    advance_to(api, "M1")

    # 07 add 칼슘마그네슘 via product search
    sh = Shot(browser, base, "07_add_supplement")
    sh.pause(0.6)
    sh.click("#sup-text")
    sh.page.locator("#sup-text").press_sequentially("뼈 건강엔 칼슘마그네슘", delay=110)
    sh.page.wait_for_selector("#sup-sugg:not([hidden]) .sugg-item", timeout=10000)
    sh.pause(1.6)
    item = sh.page.locator("#sup-sugg .sugg-item", has_text="한미양행").first
    sh.move_to(item, 0.5)
    sh.page.mouse.down()
    sh.page.mouse.up()
    sh.pause(0.8)
    sh.act(lambda: sh.click("#sup-send"), "/api/live/add_supplement")
    for _ in range(3):                         # a product-confirm step first (if the agent asks), then the proposal
        wait_card(sh)
        if sh.page.locator(".ask [data-pick]").count() and not sh.page.locator("#all-ok").count():
            sh.show(".ask", "start", 2.4)
            pick = sh.page.locator(".ask button[data-pick]:not([data-pick=none])").first
            sh.act(lambda p=pick: sh.click(p), "/api/live/decide")
            continue
        break
    sh.show(".ask", "start", 0.8)
    sh.spotlight(".ask", 2.2)
    sh.show(".ask-f", "end", 1.0)
    sh.approve_all()
    sh.pause(2.0)
    sh.close()
    view = api.get("/api/live/view")
    if view.get("pending"):
        answer_pending(api, view, "M1")

    advance_to(api, "HS1")

    # 09 red ginseng label photo → bleeding note with warfarin → rest until consult
    sh = Shot(browser, base, "09_photo_hongsam")
    sh.pause(0.6)
    sh.move_to(sh.page.locator("#sup-photo"), 0.4)
    s = sh.now()
    with sh.page.expect_response(lambda r: "/api/live/photo" in r.url, timeout=240000):
        with sh.page.expect_file_chooser() as fc:      # the click sets the photo kind (supplement)
            sh.page.mouse.down()
            sh.page.mouse.up()
        fc.value.set_files(str(HONGSAM))
    sh.page.wait_for_timeout(350)
    if sh.now() - s > 2.0:
        sh.waits.append([s, sh.now()])
    print(f"   09: photo read {sh.now() - s:.1f}s", flush=True)
    sh.page.wait_for_selector("#photo-box:not([hidden]) #photo-send", timeout=10000)
    sh.show("#photo-box", "center", 2.6)
    sh.act(lambda: sh.click("#photo-send"), "/api/live/add_supplement")
    for _ in range(3):
        wait_card(sh)
        if sh.page.locator(".ask [data-pick]").count() and not sh.page.locator("#all-ok").count():
            sh.show(".ask", "start", 2.2)
            pick = sh.page.locator(".ask button[data-pick]:not([data-pick=none])").first
            sh.act(lambda p=pick: sh.click(p), "/api/live/decide")
            continue
        break
    sh.show(".ask", "start", 0.8)
    sh.spotlight(".ask", 2.4)
    sh.show(".ask-f", "end", 1.0)
    sh.approve_all()
    sh.pause(1.0)
    sh.page.evaluate("() => { const r = document.getElementById('right'); if (r) r.scrollTo({top: 0, behavior: 'smooth'}); }")
    sh.pause(2.2)
    sh.close()
    view = api.get("/api/live/view")
    if view.get("pending"):
        answer_pending(api, view, "HS1")

    # 10 a mistaken 먹었어 on a reminder → 취소 (undo)
    advance_to(api, "D13-0730")
    sh = Shot(browser, base, "10_undo")
    sh.pause(0.3)
    sh.next_event()
    sh.pause(0.6)
    sh.act(lambda: sh.click(sh.page.locator("#feed button.take").last), "/api/live/taken")
    sh.pause(1.0)
    sh.act(lambda: sh.click(sh.page.locator("#feed button[data-untake]").last), "/api/live/untake")
    sh.pause(1.6)
    sh.close()
    view = api.get("/api/live/view")
    return {"run": view["run_dir"], "cost": view.get("cost"), "tokens": view.get("tokens")}


# --- cards ----------------------------------------------------------------------------------------------------------

CARD_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body { width: 1280px; height: 720px; font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif; background: #f4f3ee;
       color: #1d1d1b; display: flex; flex-direction: column; justify-content: center; padding: 70px 96px; word-break: keep-all; }
.k { color: #2c6e63; font-weight: 700; font-size: 26px; letter-spacing: .02em; margin-bottom: 20px; }
h1 { font-size: 64px; line-height: 1.2; font-weight: 800; }
h2 { font-size: 44px; line-height: 1.3; font-weight: 700; margin-bottom: 26px; }
p { font-size: 30px; line-height: 1.6; color: #3d3d3a; }
.sub { font-size: 30px; color: #55554f; margin-top: 18px; }
.small { font-size: 20px; color: #77776f; margin-top: 40px; }
.row { display: flex; gap: 22px; align-items: center; }
.box { background: #fff; border: 2px solid #d9d7cf; border-radius: 18px; padding: 18px 24px; font-size: 25px; line-height: 1.45; }
.box b { display: block; font-size: 27px; color: #1d1d1b; }
.box.g { border-color: #2c6e63; } .box.y { border-color: #c98a1a; background: #fff8ea; } .box.p { border-color: #5b5bb8; }
.arr { font-size: 40px; color: #8a8a80; }
table { border-collapse: collapse; font-size: 30px; margin-top: 10px; }
th, td { padding: 14px 30px; border-bottom: 2px solid #dedcd3; text-align: center; }
th:first-child, td:first-child { text-align: left; }
tr.me td { font-weight: 800; color: #2c6e63; }
.bottle { display: inline-block; width: 120px; height: 160px; border-radius: 20px 20px 14px 14px; margin-right: 18px;
          border: 3px solid #555; position: relative; font-size: 20px; text-align: center; padding-top: 70px; background: #fff; }
.bottle:before { content: ''; position: absolute; top: -26px; left: 28px; width: 58px; height: 26px; border: 3px solid #555;
                 border-bottom: 0; border-radius: 8px 8px 0 0; background: #e9e6dc; }
.tl { display: grid; grid-template-columns: 150px 1fr; gap: 10px 20px; font-size: 28px; margin-top: 10px; }
.tl .t { font-weight: 700; color: #2c6e63; }
.memo { display: inline-block; background: #fff59a; padding: 16px 24px; transform: rotate(-2deg); font-size: 28px;
        box-shadow: 0 4px 10px rgba(0,0,0,.12); margin-top: 26px; }
.think { background: #fff; border: 3px solid #555; border-radius: 60px; padding: 40px 56px; font-size: 40px; display: inline-block; }
.ph { border: 4px dashed #b54a3a; background: #fff; border-radius: 18px; padding: 50px; text-align: center; }
code { font-family: Consolas, 'Courier New', monospace; font-size: .86em; background: #e8efec; color: #1f5a50;
       padding: 1px 8px; border-radius: 6px; white-space: nowrap; }
.arch { display: grid; grid-template-columns: 190px 40px 1fr 40px 290px; align-items: center; }
.arch .box { font-size: 21px; padding: 14px 18px; } .arch .box b { font-size: 24px; margin-bottom: 4px; }
.arch .box code { display: inline-block; margin: 3px 0; font-size: 19px; }
.inner { border: 2px dashed #9b9bd6; border-radius: 12px; padding: 8px 12px; margin-top: 8px; background: #f7f7fd; }
.chips { display: flex; gap: 14px; margin-top: 18px; }
.chips div { flex: 1; background: #fff; border: 2px solid #d9d7cf; border-radius: 14px; padding: 10px 14px; font-size: 19px;
             line-height: 1.4; } .chips code { font-size: 18px; }
"""

CARDS_HTML = {
    "01a_person": """<div class="k">사용자와 문제</div><h2>55세 A씨 · 매일 아침 영양제 네 개</h2>
      <div class="row" style="margin-top:40px"><span class="bottle">종합<br>비타민</span><span class="bottle">오메가3</span>
      <span class="bottle">칼슘<br>+D</span><span class="bottle">철분</span></div>
      <p style="margin-top:44px">이번 달부터 <b>갑상선 약</b>이 새로 생겼습니다.</p>""",
    "01b_schedule": """<div class="k">사용자와 문제</div><h2>약이 늘 때마다 다시 따지는 하루 시간표</h2>
      <div class="tl"><span class="t">06:30</span><span>갑상선 약 (공복)</span><span class="t">07:30</span><span>종합비타민 · 오메가3 · 칼슘 · 철분 ?</span>
      <span class="t">12:00</span><span>점심</span><span class="t">19:00</span><span>저녁</span></div>
      <div class="memo">갑상선 약 ↔ 철분·칼슘 4시간 띄우기!</div>""",
    "01c_think": """<div class="k">사용자와 문제</div>
      <div class="think">‘알아서 계산해 알려 주는<br>알리미가 없을까?’</div>
      <p style="margin-top:36px">— A씨</p>""",
    "02a_title": """<h1>Pill so good</h1>
      <div class="sub">새 약·새 영양제가 생기면 알아서 점검하는 영양제 비서</div>
      <p style="margin-top:40px">LangChain Deep Agents · 실제 모델로 동작하는 개인 에이전트</p>""",
    "03_arch": """<div class="k" style="margin-top:-40px">구조 · LangChain 구성</div>
      <div class="arch">
        <div class="box"><b>이벤트</b>처방 문자<br>새 영양제<br>먹었어<br>남은 약</div><span class="arr">→</span>
        <div style="display:flex;flex-direction:column;gap:14px">
          <div class="box g"><b>규칙 관문 · LLM 없음</b><code>@traceable("rule-gate · …")</code><br>답이 정해진 일: 알림 · 기록 · 중복은 조용히</div>
          <div class="box p"><b>비서 (Deep Agents)</b><code>create_deep_agent</code> 파일 도구 · 하위 에이전트 끔
            <div class="inner">읽기 도구 <code>review_prescription</code> <code>review_supplement</code> <code>review_event</code><br>식약처 원문 · 이전 상태 확인 → 바꿀 내용 제안</div></div>
        </div><span class="arr">→</span>
        <div class="box y"><b>사용자 승인</b><code>interrupt_on</code><br>approve / reject<br>→ <code>Command(resume=…)</code><br>승인해야만 반영<br>거절도 기억</div>
      </div>
      <div class="chips">
        <div>모델 <code>init_chat_model</code><br>Haiku 5.5 · 키 없으면 stub</div>
        <div>체크포인터 <code>InMemorySaver</code><br>이벤트마다 <code>thread_id</code></div>
        <div><b>LangSmith</b> 관문 + 에이전트 실행<br>태그 = 이벤트 id (예: L1)</div>
      </div>""",
    "12a_numbers": """<div class="k">결과 · 4주 데모 63개 판단 (Haiku 2회)</div>
      <table><tr><th>방식</th><th>놓침</th><th>오경보</th><th>중복 알림</th></tr>
      <tr><td>B1 매번 알리기</td><td>0</td><td>43</td><td>5</td></tr>
      <tr><td>B2 점검 결과 그대로 전달</td><td>0</td><td>7</td><td>5</td></tr>
      <tr class="me"><td>Pill so good</td><td>0</td><td>0</td><td>0</td></tr></table>
      <div class="small">낮을수록 좋음 · 출처 eval/results/scenario_demo.md · 모의 데이터</div>""",
    "12b_langsmith_placeholder": """<div class="ph"><h2>[자리 표시] LangSmith 추적 화면</h2>
      <p>프로젝트 supplement-assistant · 태그 L1로 거른 목록: rule-gate · prescription_added + 에이전트 실행(승인 대기에서 멈춤)
      + 재개 실행 → 첫 실행 펼침(review_prescription → interrupt) → 재개 실행 펼침(update_schedule → notify → conclude)</p>
      <p style="margin-top:20px;color:#b54a3a">사용자가 로그인해 직접 녹화한 영상으로 교체<br>
      submission/video/shots/12b_langsmith.webm (또는 .mp4)로 저장하면 make_video가 자동으로 씁니다</p></div>""",
    "12c_langsmith_eval": """<div class="ph"><h2>[자리 표시] LangSmith 평가 실험</h2>
      <p>데이터셋 pill-so-good-judgments-demo (63개)<br>비서 0/0/0 · B1 0/43/5 · B2 0/7/5 (놓침/오경보/중복)</p>
      <p style="margin-top:20px;color:#b54a3a">실험 화면 녹화를 submission/video/shots/12c_langsmith_eval.webm (또는 .mp4)로 저장하면
      make_video가 자동으로 씁니다</p></div>""",
    "13_end": """<h1>Pill so good</h1>
      <div class="sub">약이 바뀔 때마다 하던 계산은 비서에게</div>
      <p style="margin-top:40px">github.com/〈공개 저장소 주소 — 공개 후 입력〉</p>
      <div class="small">모의 데이터 · 의료 판단이 아니며 복용 결정은 약사·의사와 상담하세요</div>""",
}


def make_cards(browser) -> None:
    print("cards", flush=True)
    CARDS.mkdir(parents=True, exist_ok=True)
    pg = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
    for name, body in CARDS_HTML.items():
        pg.set_content(f"<!doctype html><html lang=ko><head><meta charset=utf-8><style>{CARD_CSS}</style></head>"
                       f"<body>{body}</body></html>")
        pg.wait_for_timeout(150)
        pg.screenshot(path=str(CARDS / f"{name}.png"))
        print(f"   {name}.png", flush=True)
    pg.close()


# --- server ---------------------------------------------------------------------------------------------------------

def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_server(port: int, model: str) -> subprocess.Popen:
    if port_open(port):
        raise SystemExit(f"port {port} is already in use: pick another --port")
    log = open(OUT / "server.log", "w", encoding="utf-8")
    # this interpreter (uv run --with playwright on the project env) so terminate() stops the server itself
    proc = subprocess.Popen([sys.executable, "-m", "agent.web", "--port", str(port), "--model", model],
                            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        if port_open(port):
            return proc
        time.sleep(0.5)
    proc.terminate()
    raise SystemExit("server did not start (see submission/video/server.log)")


def take_c(browser, api: Api, base: str) -> dict:
    """Shot 05 again, as the narration says it: the thyroid prescription comes in as a photo of the medicine bag
    (instead of the fixture's pharmacy text L1). Replaces 05_prescription.webm only; the rest of take A is kept."""
    print("take C", flush=True)
    api.post("/api/live/start", {"track": "demo"})
    advance_to(api, "L1")                      # R0 start check answered off-camera, as in take A
    sh = Shot(browser, base, "05_prescription")
    sh.pause(0.6)
    sh.move_to(sh.page.locator("#rx-photo"), 0.4)
    s = sh.now()
    with sh.page.expect_response(lambda r: "/api/live/photo" in r.url, timeout=240000):
        with sh.page.expect_file_chooser() as fc:      # the click sets the photo kind (medicine)
            sh.page.mouse.down()
            sh.page.mouse.up()
        fc.value.set_files(str(SYNTHROID))
    sh.page.wait_for_timeout(350)
    if sh.now() - s > 2.0:
        sh.waits.append([s, sh.now()])
    print(f"   05: photo read {sh.now() - s:.1f}s", flush=True)
    sh.page.wait_for_selector("#photo-box:not([hidden]) #photo-send", timeout=10000)
    sh.show("#photo-box", "center", 2.6)
    sh.act(lambda: sh.click("#photo-send"), "/api/live/prescription")
    for _ in range(3):
        wait_card(sh)
        if sh.page.locator(".ask [data-pick]").count() and not sh.page.locator("#all-ok").count():
            sh.show(".ask", "start", 2.2)
            pick = sh.page.locator(".ask button[data-pick]:not([data-pick=none])").first
            sh.act(lambda p=pick: sh.click(p), "/api/live/decide")
            continue
        break
    sh.show(".ask", "start", 0.8)
    sh.spotlight(".ask", 2.2)
    sh.show(".ask .act:nth-of-type(3)", "center", 1.8)
    sh.show(".ask-f", "end", 1.2)
    sh.approve_all()
    sh.pause(2.2)
    sh.close()
    return {"05": "photo"}


def take_d(browser, api: Api, base: str) -> dict:
    """Shot 14: two medicines that should not simply be taken together, from different clinics. The simulated person 4
    story up to CL4 (same ingredient), then a typed prescription that MFDS DUR pairs as 병용금기 with her statin."""
    print("take D", flush=True)
    api.post("/api/live/start", {"track": "clinics"})
    advance_to(api, "CL4")
    sh = Shot(browser, base, "14a_same_ingredient")
    sh.pause(0.5)
    sh.next_event()
    wait_card(sh)
    sh.show(".ask", "start", 0.8)
    sh.spotlight(".ask", 2.4)
    sh.approve_all()
    sh.pause(0.8)
    sh.close()
    sh = Shot(browser, base, "14b_contraindicated")
    sh.pause(0.3)
    sh.click("#rx-text")
    sh.page.locator("#rx-text").fill("[피부과 앞 약국] 한올이트라코나졸정 1정 / 1일 1회 아침 식후 / 7일분")
    sh.pause(0.7)
    sh.act(lambda: sh.click("#rx-send"), "/api/live/prescription")
    wait_card(sh)
    sh.show(".ask", "start", 0.8)
    sh.spotlight(".ask", 3.0)
    sh.pause(0.6)
    sh.close()
    view = api.get("/api/live/view")
    acts = [a["tool"] for a in view["pending"]["actions"]]
    print(f"   D: {acts}", flush=True)
    return {"run": view["run_dir"], "cost": view.get("cost"), "tokens": view.get("tokens"), "actions": acts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--start-server", action="store_true", help="start (and afterwards stop) our own server on --port")
    ap.add_argument("--only", choices=["A", "B", "C", "D", "cards"], action="append", help="default: all")
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from playwright.sync_api import sync_playwright

    parts = args.only or ["cards", "A", "B", "C", "D"]
    SHOTS.mkdir(parents=True, exist_ok=True)
    CARDS.mkdir(parents=True, exist_ok=True)
    base = f"http://127.0.0.1:{args.port}"
    proc = start_server(args.port, args.model) if args.start_server and parts != ["cards"] else None
    takes_file = SHOTS / "takes.json"
    takes = json.loads(takes_file.read_text(encoding="utf-8")) if takes_file.exists() else {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=not args.headed)
            api = Api(base)
            if "cards" in parts:
                make_cards(browser)
            if "A" in parts:
                takes["A"] = take_a(browser, api, base)
                print(f"take A: {takes['A']}", flush=True)
            if "B" in parts:
                takes["B"] = take_b(browser, api, base)
                print(f"take B: {takes['B']}", flush=True)
            if "C" in parts:
                takes["C"] = take_c(browser, api, base)
                print(f"take C: {takes['C']}", flush=True)
            if "D" in parts:
                takes["D"] = take_d(browser, api, base)
                print(f"take D: {takes['D']}", flush=True)
            browser.close()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(SHOTS / "_raw", ignore_errors=True)
        takes_file.write_text(json.dumps(takes, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
