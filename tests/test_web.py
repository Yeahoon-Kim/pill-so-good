"""Web screen API, offline (stub model): live session with a person's approve/reject, off-script input, notify-level
switch, recorded-run view, and the HTTP layer."""
import json
import re
import threading
import time
import urllib.error
import urllib.request

import pytest

from agent.web import views
from agent.web.server import App, ApiError, run_view, serve


@pytest.fixture
def app(tmp_path):
    return App("stub", out_root=tmp_path)


def marks(view):
    return [(s["id"], s["mark"]) for s in view["steps"]]


def test_live_main_track_approve_reject_silence_duplicate(app, tmp_path):
    v = app.post("/api/live/start", {"track": "main"})
    assert v["steps"] == [] and v["next_event"]["id"] == "S1" and v["pending"] is None

    v = app.post("/api/live/next", {})                           # S1 → proposal waits for the person
    assert v["pending"]["event"] == "S1"
    tools = {a["tool"] for a in v["pending"]["actions"]}
    assert tools == {"update_schedule", "notify"}
    sched = next(a for a in v["pending"]["actions"] if a["tool"] == "update_schedule")
    assert sched["changes"], "schedule diff shown on the card"
    assert marks(v)[-1] == ("S1", "제안 · 승인 대기")
    with pytest.raises(ApiError):                                # cannot move on while a proposal waits
        app.post("/api/live/next", {})

    v = app.post("/api/live/decide", {"decisions": {"update_schedule": "approve", "notify": "approve"}})
    assert v["pending"] is None
    assert ("S1", "제안 · 승인") in marks(v) and marks(v)[-1][1] == "승인"
    times = {e["time"] for e in v["current_state"]["schedule"] if e["kind"] == "supplement"}
    assert "07:30" in times and len(times) > 1                    # schedule really changed after approval

    v = app.post("/api/live/next", {})                           # S4 warfarin: pause + notify
    assert {a["tool"] for a in v["pending"]["actions"]} == {"pause_supplement", "notify"}
    v = app.post("/api/live/decide", {"decisions": {"pause_supplement": "reject", "notify": "approve"},
                                      "message": "오메가3는 계속 먹을게요"})
    assert ("S4", "제안 · 일부 거절") in marks(v)
    omega = next(s for s in v["current_state"]["supplements"] if s["slot"] == "오메가3")
    assert omega["active"]                                       # the person's reject is what happened
    assert any(q["event"] == "S4" for q in v["outputs"]["questions"])

    v = app.post("/api/live/next", {})                           # S6 → silence with the reason
    s6 = v["steps"][-1]
    assert s6["mark"] == "침묵" and s6["reason"] and s6["decider"] == "Deep Agents"
    v = app.post("/api/live/next", {})                           # S7 duplicate → gate, no LLM
    s7 = v["steps"][-1]
    assert s7["mark"] == "건너뜀" and s7["decider"].startswith("규칙 관문") and not s7["tools"]
    assert v["remaining"] == 0 and v["next_event"] is None

    run = v["run_dir"]                                           # absolute: written under the test's out_root
    trace = [json.loads(line) for line in open(f"{run}/trace.jsonl", encoding="utf-8")]
    types = {t["type"] for t in trace}
    assert {"event", "gate", "tool_call", "tool_result", "interrupt", "decision", "final"} <= types
    decisions = [t for t in trace if t["type"] == "decision" and t["by"] == "user"]
    assert {(d["tool"], d["decision"]) for d in decisions} >= {("pause_supplement", "reject"), ("notify", "approve")}

    rec = run_view(str(run), (tmp_path,))                         # the same run in record mode, step by step
    assert marks(rec) == marks(v)
    assert not rec["final_only"] and all(s["key"] in rec["states"] for s in rec["steps"])


def test_live_off_script_inputs_and_notify_level(app):
    app.post("/api/live/start", {"track": "main"})
    v = app.post("/api/live/profile", {"notify_level": "warning_only"})
    assert v["notify_level"] == "warning_only" and v["steps"][-1]["type"] == "profile"
    v = app.post("/api/live/next", {})                           # S1 with 경고만: schedule only, no notify
    assert {a["tool"] for a in v["pending"]["actions"]} == {"update_schedule"}
    v = app.post("/api/live/decide", {"decisions": {"update_schedule": "approve"}})
    v = app.post("/api/live/prescription", {"text": "[튼튼약국] 타이레놀정500mg 1정 1일 3회 아침/점심/저녁 식후 3일분 (2026-12-15)",
                                            "at": "2026-12-15T13:20"})
    assert v["steps"][-1]["id"] == "U1" and v["steps"][-1]["mark"] == "침묵"
    v = app.post("/api/live/taken", {"at": "2026-12-16T06:35"})   # "먹었어" near the 06:30 levothyroxine slot
    st = v["steps"][-1]
    assert st["type"] == "dose_taken" and st["mark"] == "건너뜀" and "복용 기록" in st["reason"]
    with pytest.raises(ApiError):
        app.post("/api/live/profile", {"notify_level": "loud"})
    with pytest.raises(ApiError):
        app.post("/api/live/decide", {"decisions": {"notify": "approve"}})   # nothing pending


def test_record_view_of_committed_cli_run():
    v = run_view("runs/step2_haiku_x3/run1")
    assert v["mode"] == "record" and "haiku" in v["model"]
    by_id = {s["id"]: s for s in v["steps"]}
    assert by_id["S9>stock_low"]["mark"] == "침묵"                # resolved item: stayed quiet
    assert by_id["S3-due"]["mark"] == "건너뜀"                    # duplicate dose: skipped with reason
    assert by_id["S8>stock_low"]["mark"] == "제안 · 승인"
    assert v["outputs"]["refills"] and v["final_only"]
    with pytest.raises(ApiError):
        run_view("agent")                                        # only folders under runs/


def test_http_layer(tmp_path):
    httpd = serve("127.0.0.1", 0, "stub", out_root=tmp_path)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()

    try:
        status, html = call("/")
        assert status == 200 and "영양제 비서".encode() in html
        assert b'src="http' not in html and b'href="http' not in html and b"@import" not in html   # works offline
        for font in re.findall(rb'url\("?/fonts/([^")]+)', html):       # bundled Pretendard, served locally
            status, body = call("/fonts/" + font.decode())
            assert status == 200 and body[:4] == b"wOF2"
        for bad in ("/fonts/..%2Fserver.py", "/fonts/../server.py", "/fonts/LICENSE.txt"):
            with pytest.raises(urllib.error.HTTPError) as e:
                call(bad)
            assert e.value.code == 404
        meta = json.loads(call("/api/meta")[1])
        assert {t["id"] for t in meta["tracks"]} >= {"main", "P1", "refill", "antibiotic", "rejected"}
        assert any(r["path"] == "runs/step2_haiku_x3/run1" for r in meta["runs"])
        v = json.loads(call("/api/live/start", {"track": "rejected"})[1])
        v = json.loads(call("/api/live/next", {})[1])
        assert v["pending"]["event"] == "R-S4"
        v = json.loads(call("/api/live/decide", {"decisions": {"pause_supplement": "reject", "notify": "reject"}})[1])
        assert v["steps"][0]["mark"] == "제안 · 거절"
        with pytest.raises(urllib.error.HTTPError) as e:
            call("/api/run?path=../agent")
        assert e.value.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()


# --- live progress while the agent works; what '먹었어' recorded ----------------------------------------------------

def test_progress_endpoint_lifecycle_over_http(tmp_path):
    """The page polls /api/live/progress while the blocking POST runs: steps come from the agent's tool calls, in
    plain words, and the progress GET is answered even though the POST holds the app lock."""
    httpd = serve("127.0.0.1", 0, "stub", out_root=tmp_path)
    app = httpd.RequestHandlerClass.app_
    app.progress.delay = 0.4                                    # the stub answers instantly: slow each model call
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())

    try:
        assert call("/api/live/progress")["active"] is False
        call("/api/live/start", {"track": "main"})
        done = {}
        t = threading.Thread(target=lambda: done.update(v=call("/api/live/next", {})))
        t.start()
        seen = []
        while t.is_alive():
            p = call("/api/live/progress")
            if p["active"]:
                seen.append(p)
            time.sleep(0.1)
        t.join()
        assert seen and seen[0]["what"] == "다음 이벤트"
        mid = [p for p in seen if p["steps"]]
        assert mid, "steps show up while the POST is still running"
        assert mid[0]["steps"][0]["label"] == views.step_label(mid[0]["steps"][0]["tool"])
        assert any(p["thinking"] for p in seen) and seen[-1]["elapsed"] > 0
        final = call("/api/live/progress")
        assert final["active"] is False and final["steps"] and all(s["done"] for s in final["steps"])
        assert done["v"]["pending"]["event"] == "S1"            # the POST's own answer is unchanged
        step = done["v"]["steps"][-1]
        assert [s["label"] for s in final["steps"]] == step["plain_steps"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_step_labels_have_fallback():
    assert views.step_label("review_prescription").startswith("처방")
    for name in ("review_stock", "review_end", "get_context"):
        assert "(" not in views.step_label(name)                # named in the map
    assert views.step_label("review_somethingnew") == "점검 (somethingnew)"
    assert views.step_label("zzz") == "확인 작업 (zzz)"
    assert views.plain_steps(["pause_supplement", "pause_supplement", "notify"]) == ["영양제 쉬기 제안 작성", "알림 문구 작성"]


def test_reminder_items_taken_one_by_one_and_undone(app):
    v = app.post("/api/live/start", {"track": "demo"})
    v = app.post("/api/live/next", {})                           # R0 start check → schedule fix, approve it
    v = app.post("/api/live/decide", {"decisions": {a["tool"]: "approve" for a in v["pending"]["actions"]}})
    v = app.post("/api/live/next", {})                           # L1 prescription → proposal
    v = app.post("/api/live/decide", {"decisions": {a["tool"]: "approve" for a in v["pending"]["actions"]}})
    v = app.post("/api/live/next", {})                           # D02-0630 reminder
    due = v["steps"][-1]
    assert due["type"] == "dose_due" and due["mark"] == "행동" and due["intake"] == {}
    slot, item = due["gate"]["detail"]["slot"], due["gate"]["detail"]["reminded"][0]
    opts = v["taken_options"]
    assert opts["slot"] == slot and item["ref"] in {i["ref"] for i in opts["items"]}

    v = app.post("/api/live/taken", {"slot": slot, "items": [item["ref"]]})   # the button under the reminder
    taken = v["steps"][-1]
    assert taken["type"] == "dose_taken" and [i["ref"] for i in taken["taken_items"]] == [item["ref"]]
    due = next(s for s in v["steps"] if s["key"] == due["key"])
    assert set(due["intake"]) == {item["ref"]} and due["intake"][item["ref"]]["event_id"] == taken["id"]
    assert next(i for i in v["taken_options"]["items"] if i["ref"] == item["ref"])["taken_at"]
    with pytest.raises(ApiError):
        app.post("/api/live/taken", {"slot": slot, "items": []})           # a checklist with nothing ticked

    v = app.post("/api/live/untake", {"slot": slot, "items": [item["ref"]]})  # 취소 under the reminder
    due = next(s for s in v["steps"] if s["key"] == due["key"])
    assert due["intake"] == {} and v["steps"][-1]["mark"] == "되돌림"


def test_record_view_names_what_was_taken_and_reminders_marked():
    v = run_view("runs/demo_haiku_x2/run2")
    taken = [s for s in v["steps"] if s["type"] == "dose_taken" and s["gate"]["detail"].get("recorded")]
    assert taken and all(s["taken_items"] and all(i["name"] for i in s["taken_items"]) for s in taken)
    assert all(i["ref"] for s in taken for i in s["taken_items"])  # from the gate's record, not the typed words
    marked = [s for s in v["steps"] if s["type"] == "dose_due" and s.get("intake")]
    assert marked, "a reminder whose item was later recorded as taken"
    s = marked[0]
    assert set(s["intake"]) <= {r["ref"] for r in s["gate"]["detail"]["reminded"]}


def test_evidence_from_bundled_review_results():
    rx = {"status": "recorded", "drug": {"name": "씬지로이드정0.1밀리그램"},
          "conflicts": {"has_specific": True, "summary": [], "note": "",
                        "items": [{"level": "warn", "ingredient": "철", "title": "철 → 갑상선호르몬", "text": "4시간 띄우기",
                                   "advice": "간격", "source": "ODS_FE", "source_title": "Iron Fact Sheet"}]}}
    ev = {"event_type": "stock_low", "stock": {"status": "known", "remaining": 5, "days_left": 5, "last_dose_on": "2026-12-31",
                                               "visit_by": "2026-12-30", "refills_registered": []}}
    st = {"tools": [{"name": "review_prescription", "args": {}, "result": json.dumps(rx, ensure_ascii=False)},
                    {"name": "review_event", "args": {}, "result": json.dumps(ev, ensure_ascii=False)}], "gate": None}
    out = views.evidence(st)
    assert out[0]["kind"] == "engine" and out[0]["sources"] == [{"id": "ODS_FE", "title": "Iron Fact Sheet", "publisher": ""}]
    assert out[1]["kind"] == "stock" and "5개" in out[1]["title"]
    cut = json.dumps(rx, ensure_ascii=False)[:-5]                    # cut in an old trace: still read
    old = views.evidence({"tools": [{"name": "review_prescription", "result": cut}], "gate": None})
    assert old and old[0]["title"] == "철 → 갑상선호르몬" and old[0]["sources"][0]["id"] == "ODS_FE"
    clean = {"status": "recorded", "drug": {"name": "타이레놀"}, "conflicts": {"items": [], "note": "없음"}}
    assert views.evidence({"tools": [{"name": "review_prescription", "result": json.dumps(clean)}], "gate": None})[0]["level"] == "none"


def test_live_add_supplement_card_evidence_and_revert(app):
    """'영양제 추가' in live mode: product card in the feed, approval card, evidence table, then 되돌리기."""
    app.post("/api/live/start", {"track": "demo"})
    v = app.post("/api/live/next", {})                           # R0 start check → approve the schedule fix
    v = app.post("/api/live/decide", {"decisions": {a["tool"]: "approve" for a in v["pending"]["actions"]}})
    v = app.post("/api/live/next", {})                           # L1 → proposal, approve it
    v = app.post("/api/live/decide", {"decisions": {"update_schedule": "approve", "notify": "approve"}})
    meta = app.meta()
    assert any(p["name"] == "뼈 건강엔 칼슘마그네슘" and p["role"] == "addable" for p in meta["products"])
    with pytest.raises(ApiError):
        app.post("/api/live/add_supplement", {"text": "  "})
    v = app.post("/api/live/add_supplement", {"text": "뼈 건강엔 칼슘마그네슘 (한미양행)", "at": "2026-12-04T20:10"})
    st = v["steps"][-1]
    assert st["type"] == "supplement_added" and st["mark"] == "제안 · 승인 대기"
    assert st["product"]["name"] == "뼈 건강엔 칼슘마그네슘" and any("칼슘 합계 900 mg" in x for x in st["product"]["overlap"])
    card = next(a for a in v["pending"]["actions"] if a["tool"] == "add_supplement")
    assert card["slot"] == "칼슘마그네슘" and card["changes"][0]["to"] == ["19:00"]
    kinds = [e["kind"] for e in st["evidence"]]
    assert kinds[:2] == ["product", "slot"] and "engine" in kinds
    assert any(r["name"] == "칼슘" and r["total"] == "900 mg" for r in st["evidence"][0]["rows"])
    assert any("ODS_SCOOP2011" in e["text"] for e in st["evidence"] if e["kind"] == "slot")
    v = app.post("/api/live/decide", {"decisions": {"add_supplement": "approve", "notify": "approve"}})
    assert any(s["report_no"] == "200400150831812" for s in v["current_state"]["supplements"])
    uid = st["id"]
    v = app.post("/api/live/revert", {"target": uid})
    assert v["steps"][-1]["mark"] == "되돌림"
    assert not any(s["report_no"] == "200400150831812" for s in v["current_state"]["supplements"])
    v = app.post("/api/live/add_supplement", {"text": "대원헬스 철분35"})          # already in her list: gate, quiet
    assert v["steps"][-1]["mark"] == "건너뜀" and v["pending"] is None


def test_live_mine_starts_blank_with_own_age_and_takes_own_inputs(app, tmp_path):
    """'내 정보로 시작': no supplements, no scripted events, the person's age/sex; their own inputs drive the agent."""
    menu = [t["id"] for t in app.meta()["menu"]]
    assert menu[0] == "mine" and len(menu) == 6 and set(menu) <= {t["id"] for t in app.meta()["tracks"]}
    with pytest.raises(ApiError):
        app.post("/api/live/start", {"track": "mine", "me": {"age": "abc", "sex": "F"}})
    v = app.post("/api/live/start", {"track": "mine", "me": {"age": 62, "sex": "M"}})
    assert v["track"] == "mine" and v["next_event"] is None and v["clock"]
    assert v["persona"]["text"].startswith("62세 남성 · 내 정보로 시작")
    assert (tmp_path / v["run_dir"].split("/")[-1]).name.endswith("_mine")
    with pytest.raises(ApiError):
        app.post("/api/live/next", {})                            # nothing scripted
    v = app.post("/api/live/add_supplement", {"text": "뼈 건강엔 칼슘마그네슘", "report_no": "200400150831812"})
    if v["pending"]:
        v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    v = app.post("/api/live/prescription", {"text": "[약국] 씬지로이드정0.1mg 1정 / 1일 1회 아침 식전(공복) / 30일분"})
    assert v["pending"] and "update_schedule" in {a["tool"] for a in v["pending"]["actions"]}


def test_live_late_track_is_in_menu_and_replays_clean(app, tmp_path):
    """모의 사용자 2 ('late', fixtures/live_late.json): in the live menu, 12 scripted events, zero failures under the stub."""
    from pathlib import Path
    from agent.run import run_once
    from agent.stub_model import RuleBasedChatModel
    meta = app.meta()
    late = next(m for m in meta["menu"] if m["id"] == "late")
    assert late["events"] == 12 and "P2" not in [m["id"] for m in meta["menu"]]
    fx = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "live_late.json").read_text(encoding="utf-8"))
    rows = run_once(fx, RuleBasedChatModel(), tmp_path / "late")
    assert len(rows) == 18
    bad = [r for r in rows if not r.get("pass")]
    assert not bad, [(r["event"], r.get("why")) for r in bad]


def test_live_same_tool_cards_are_answered_one_by_one(app):
    """Three pause_supplement cards in one approval (antibiotic): each card's 승인/거절 is its own ("<tool>#<i>")."""
    app.post("/api/live/start", {"track": "antibiotic"})
    v = app.post("/api/live/next", {})
    acts = v["pending"]["actions"]
    pauses = [i for i, a in enumerate(acts) if a["tool"] == "pause_supplement" and not a["blocked"]]
    if len(pauses) < 2:
        pytest.skip("stub proposed fewer than two pauses")
    keys = {f'{a["tool"]}#{i}': "approve" for i, a in enumerate(acts) if not a["blocked"]}
    for i in pauses[1:]:
        keys[f"pause_supplement#{i}"] = "reject"
    app.post("/api/live/decide", {"decisions": keys})
    got = [d["decision"] for d in app.live.store.decisions() if d["tool"] == "pause_supplement"]
    assert got.count("approve") == 1 and got.count("reject") == len(pauses) - 1


def test_public_demo_keeps_each_visitor_apart_and_never_uses_a_paid_model(tmp_path):
    """Public demo (HF Space): every tab sends its own X-Session; two visitors never see each other's run, the model
    is always the keyless stub whatever the page asks, photo reading is off, and visitors' runs stay out of /api/run."""
    httpd = serve("127.0.0.1", 0, None, out_root=tmp_path, public=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, body=None, sid="visitorAAAA", ok=True):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json", "X-Session": sid})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            assert not ok, e.read()
            return {"status": e.code}
    try:
        assert call("/api/meta")["public"] is True
        a = call("/api/live/start", {"track": "demo", "model": ""}, "visitorAAAA")
        assert "stub" in a["model"]
        b = call("/api/live/start", {"track": "mine", "me": {"age": 33, "sex": "M"}}, "visitorBBBB")
        call("/api/live/next", {}, "visitorAAAA")
        assert call("/api/live/view", sid="visitorAAAA")["track"] == "demo"
        vb = call("/api/live/view", sid="visitorBBBB")
        assert vb["track"] == "mine" and vb["clock"] == b["clock"]
        assert call("/api/live/view", sid="visitorCCCC", ok=False)["status"] == 409      # a new tab starts empty
        assert call("/api/live/photo", {"image": "x"}, ok=False)["status"] == 400
        assert call("/api/run?path=" + urllib.parse.quote(a["run_dir"]), ok=False)["status"] in (400, 404)
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.parametrize("fixture,track,n", [("live_bp.json", "bp", 14), ("live_clinics.json", "clinics", 10)])
def test_live_family_based_tracks_replay_clean(app, tmp_path, fixture, track, n):
    """모의 사용자 3·4: built on real multi-medicine households (sensitive drugs left out, some changed). Zero failures under the stub."""
    from pathlib import Path
    from agent.run import run_once
    from agent.stub_model import RuleBasedChatModel
    assert track in [m["id"] for m in app.meta()["menu"]]
    fx = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / fixture).read_text(encoding="utf-8"))
    rows = run_once(fx, RuleBasedChatModel(), tmp_path / track)
    assert len(rows) == n
    bad = [r for r in rows if not r.get("pass")]
    assert not bad, [(r["event"], r.get("why")) for r in bad]


def test_same_ingredient_from_two_clinics_is_warned_but_a_refill_is_not(app):
    """Two different products with the same active ingredient (은행엽건조엑스) → warning; the same product again → quiet."""
    app.post("/api/live/start", {"track": "mine", "me": {"age": 82, "sex": "F"}})
    v = app.post("/api/live/prescription", {"text": "[약국] 기넥신에프정80밀리그램 1정 / 1일 2회 아침·저녁 식후 / 30일분"})
    assert not v["pending"]
    v = app.post("/api/live/prescription", {"text": "[약국] 이티민정80밀리그램 1정 / 1일 2회 아침·저녁 식후 / 30일분"})
    acts = v["pending"]["actions"]
    assert [a["tool"] for a in acts] == ["notify"] and "은행엽건조엑스" in " ".join(acts[0]["lines"])
    app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    v = app.post("/api/live/prescription", {"text": "[약국] 기넥신에프정80밀리그램 1정 / 1일 2회 아침·저녁 식후 / 30일분"})
    assert not v["pending"]


@pytest.mark.parametrize("first,second", [("동성심바스타틴정", "영일클래리스로마이신정250mg"),
                                          ("영일클래리스로마이신정250mg", "동성심바스타틴정")])
def test_contraindicated_medicines_are_warned_in_either_order(app, first, second):
    """MFDS DUR 병용금기 (심바스타틴 + 클래리트로마이신): a warning, never a proposal to pause or change a medicine."""
    app.post("/api/live/start", {"track": "mine", "me": {"age": 70, "sex": "F"}})
    v = app.post("/api/live/prescription", {"text": f"[약국] {first} 1정 / 1일 1회 저녁 식후 / 30일분"})
    assert not v["pending"]
    v = app.post("/api/live/prescription", {"text": f"[약국] {second} 1정 / 1일 2회 아침·저녁 식후 / 7일분"})
    acts = v["pending"]["actions"]
    said = " ".join(acts[0]["lines"])
    assert [a["tool"] for a in acts] == ["notify"]
    assert "병용금기" in said and "심바스타틴" in said and "클래리트로마이신" in said and "근" in said


def test_unrelated_medicines_stay_quiet(app):
    app.post("/api/live/start", {"track": "mine", "me": {"age": 70, "sex": "F"}})
    app.post("/api/live/prescription", {"text": "[약국] 동성심바스타틴정 1정 / 1일 1회 저녁 식후 / 30일분"})
    v = app.post("/api/live/prescription", {"text": "[약국] 타이레놀정500mg 1정 / 1일 3회 식후 / 3일분"})
    assert not v["pending"]


def test_stub_reads_bedtime_and_times_a_day():
    from agent.stub_model import parse_prescription as p
    assert p("A정 1정 / 1일 1회 취침 전 / 30일분")["slots"] == ["취침 전"]
    assert p("B정 1정 / 1일 3회 식후 / 30일분")["slots"] == ["아침 식후", "점심 식후", "저녁 식후"]
    assert p("C정 1정 / 1일 1회 아침 식전(공복) / 30일분")["slots"] == ["아침 식전"]


def _until(app, event_id):
    v = app.post("/api/live/start", {"track": "demo"})
    for _ in range(150):
        if v["pending"] and v["pending"]["event"] == event_id:
            return v
        v = app.post("/api/live/decide", {"decisions": {"*": "approve"}}) if v["pending"] else app.post("/api/live/next", {})
    raise AssertionError(event_id)


def test_nutrient_bars_show_what_a_proposed_supplement_adds(app):
    v = _until(app, "FE1")
    n = v["steps"][-1]["nutrition"]
    iron = n["rows"][0]
    assert n["when"] == "승인하면 이렇게" and n["added"] and len(n["rows"]) == 4
    assert (iron["name"], iron["total"], iron["limit"], iron["over"]) == ("철", 47.0, 45.0, True)
    assert iron["before"] == 77.8 and round(iron["tick"], 1) == 15.5          # 35 mg before; 권장 7 mg of 45
    v = app.post("/api/live/decide", {"decisions": {"*": "reject"}})
    fe1 = next(s for s in v["steps"] if s["id"] == "FE1")
    assert next(r for r in fe1["nutrition"]["rows"] if r["name"] == "철")["total"] == 35.0      # rejected: not counted


def test_a_supplement_added_paused_is_not_counted_in_the_bars(app):
    v = _until(app, "HS1")
    assert v["steps"][-1]["nutrition"]["added"] is False


def test_mine_is_never_traced_even_when_env_turns_tracing_on(app, monkeypatch):
    from langsmith.run_helpers import get_current_run_tree
    from langsmith.utils import tracing_is_enabled
    from agent.run import Session
    monkeypatch.setattr("langsmith.utils.get_env_var", lambda *a, **k: "true")
    seen, handle = [], Session.handle

    def spy(self, event):
        seen.append(bool(tracing_is_enabled()))
        return handle(self, event)
    monkeypatch.setattr(Session, "handle", spy)
    from langsmith import Client
    monkeypatch.setattr(Client, "create_run", lambda self, *a, **k: None)
    app.post("/api/live/start", {"track": "mine", "me": {"age": 60, "sex": "F"}})
    app.post("/api/live/add_supplement", {"text": "뼈 건강엔 칼슘마그네슘", "report_no": "200400150831812"})
    assert seen == [False] and get_current_run_tree() is None
    assert tracing_is_enabled()                                  # the switch is local to that request
