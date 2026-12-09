"""Web screen API, offline (stub model): live session with a person's approve/reject, off-script input, notify-level
switch, recorded-run view, and the HTTP layer."""
import json
import threading
import urllib.error
import urllib.request

import pytest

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
