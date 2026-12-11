"""The long demo story (fixtures/scenario_demo.json) replays with the offline rule model: every scored event passes,
the notify-level change is applied mid-story, and the run leaves per-step state for the record viewer."""
import json
from pathlib import Path

from agent.run import run_once
from agent.stub_model import RuleBasedChatModel
from agent.web.server import render, _readonly_store
from agent.web import views

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "fixtures" / "scenario_demo.json").read_text(encoding="utf-8"))


def test_demo_fixture_shape():
    (track,) = FIXTURE["tracks"]
    events = track["events"]
    assert track["id"] == "demo" and 40 <= len(events) <= 70
    ats = [e["at"] for e in events]
    assert ats == sorted(ats) and ats[-1][:10] > "2026-12-21"           # 3+ weeks, chronological
    assert len({e["id"] for e in events}) == len(events)
    for e in events:
        if e["type"] not in ("user_decision", "profile"):
            assert e["expect"].get("action") in ("propose", "notify", "skip", "silent"), e["id"]


def test_demo_replays_with_stub(tmp_path):
    rows = run_once(FIXTURE, RuleBasedChatModel(), tmp_path)
    failed = [(r["event"], r["why"]) for r in rows if not r["pass"]]
    assert not failed, failed
    by = {r["event"]: r for r in rows}
    assert by["W10>stock_low"]["actual"] == "silent" and by["L26>stock_low"]["actual"] == "notify"
    assert not any(r["event"].endswith(">stock_low") for r in rows if r["event"] not in ("W10>stock_low", "L26>stock_low"))
    assert "notify" not in by["C1-end"]["attempted"]                     # warning_only after the profile change
    trace = [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(t["type"] == "profile" and t["notify_level"] == "warning_only" for t in trace)
    # per-step state for 기록 보기 (not only the final state)
    snaps = views.read_trace(tmp_path / "web_states.jsonl")
    data = render(trace, {"demo": _readonly_store(tmp_path / "state_demo.db")}, snaps)
    assert not data["final_only"]
    by_step = {s["id"]: s for s in data["steps"]}
    assert data["states"][by_step["L07"]["key"]]["stock"][0]["status"] == "unknown"
    assert data["states"][by_step["L06-late"]["key"]]["stock"][0]["remaining"] == 24
    assert by_step["PROF"]["mark"] == "설정"
    # new supplements: recognised product + slot (M1), ginseng kept paused with warfarin (HS1), duplicate quiet (M2)
    assert by["M1"]["actual"] == "propose" and by["HS1"]["actual"] == "propose" and by["M2"]["gate"] == "skip"
    st = data["states"][by_step["HS1-ok"]["key"]]
    hs = next(s for s in st["supplements"] if s["report_no"] == "2015000215265")
    assert not hs["active"] and "상담 전까지" in hs["paused_reason"]
    srcs = {x["id"] for e in by_step["HS1"]["evidence"] for x in e["sources"]}
    assert {"MFDS_HID_DRUG", "MFDS_I2710"} <= srcs                       # official ginseng × anticoagulant sources
    assert by["W2"]["gate"] == "skip" and by["L2"]["gate"] == "skip"     # refills not re-asked after the adds
