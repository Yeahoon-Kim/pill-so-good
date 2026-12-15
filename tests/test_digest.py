"""Digest (personalization 3, fixtures/scenario_digest.json): with `digest` on, approved info notifications wait and go out
as ONE "오늘의 요약" at the digest time; warnings, dose reminders and approvals stay immediate; off by default."""
import copy
import json
from pathlib import Path

import pytest

from agent import digest as digest_mod
from agent.run import Session, run_once, score
from agent.state import StateStore, Trace
from agent.stub_model import RuleBasedChatModel
from agent.web import views
from agent.web.server import App, ApiError
from eval.compare import compare

ROOT = Path(__file__).resolve().parents[1]
DG = json.loads((ROOT / "fixtures" / "scenario_digest.json").read_text(encoding="utf-8"))


def _track(tid, fx=DG):
    return next(t for t in fx["tracks"] if t["id"] == tid)


def _replay(tmp_path, tid, upto=None, fx=DG):
    """Run one track of the fixture with the stub model; returns (session, trace) (stops after event `upto`)."""
    t = copy.deepcopy(_track(tid, fx))
    if upto:
        t["events"] = t["events"][: [e["id"] for e in t["events"]].index(upto) + 1]
    tmp_path.mkdir(parents=True, exist_ok=True)
    trace = Trace(None)
    s = Session(t, fx["persona"], RuleBasedChatModel(), tmp_path, trace)
    for e in t["events"]:
        s.handle(e)
    return s, trace


def _records(trace, kind):
    return [r for r in trace.records if r["type"] == kind]


def test_digest_defaults_to_off(tmp_path):
    s = Session({"id": "t", "events": []}, DG["persona"], RuleBasedChatModel(), tmp_path, Trace(None))
    assert s.store.digest() == {"on": False, "at": "21:00"}
    s2, trace = _replay(tmp_path / "off", "digest_off")
    assert s2.store.digest()["on"] is False
    assert s2.store.digest_rows() == [] and s2.store.digests() == [] and not _records(trace, "digest_queued")
    assert not _records(trace, "digest")


def test_fixtures_without_digest_get_no_digest_rows(tmp_path):
    fx = json.loads((ROOT / "fixtures" / "scenario_step1.json").read_text(encoding="utf-8"))
    rows = run_once(fx, RuleBasedChatModel(), tmp_path)
    assert all(r["pass"] for r in rows) and not [r for r in rows if r["type"] == "digest"]
    assert not [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(l)["type"].startswith("digest")]


def test_info_is_deferred_and_only_info(tmp_path):
    s, trace = _replay(tmp_path, "digest", upto="DG3-ok")
    rows = {r["event_id"]: r for r in s.store.digest_rows()}
    assert set(rows) == {"DG1", "DG2"}                                       # the warning (DG3) is not queued
    assert rows["DG1"]["due"] == rows["DG2"]["due"] == "2026-12-10T21:00"
    assert [r["note"] for r in _records(trace, "digest_queued")] == ["요약으로 미룸 (21:00)"] * 2
    assert not _records(trace, "digest")                                      # nothing delivered before 21:00
    approved = [(d["event_id"], json.loads(d["args"])["level"]) for d in s.store.decisions()
                if d["tool"] == "notify" and d["decision"] == "approve"]
    assert approved == [("DG1", "info"), ("DG2", "info"), ("DG3", "warning")]   # approval itself is unchanged
    notify_results = [r["content"] for r in _records(trace, "tool_result") if r["name"] == "notify"]
    assert sum('"queued": true' in c for c in notify_results) == 2 and sum('"sent": true' in c for c in notify_results) == 1


def test_one_combined_message_at_the_digest_time(tmp_path):
    s, trace = _replay(tmp_path, "digest", upto="DG4")
    (d,) = _records(trace, "digest")
    assert d["at"] == "2026-12-10T21:00" and d["count"] == 2
    assert d["message"].startswith("오늘의 요약 · 급하지 않은 안내 2건\n1. 12-10 09:20")
    assert [ln["event_id"] for ln in d["lines"]] == ["DG1", "DG2"]           # oldest first, newest last
    assert d["message"].index("12-10 09:20") < d["message"].index("12-10 11:05")
    order = [(r["type"], (r.get("event") or {}).get("id")) for r in trace.records if r["type"] in ("digest", "event")]
    assert order.index(("digest", None)) < order.index(("event", "DG4"))      # before the first event after 21:00
    assert s.store.digest_pending() == [] and len(s.store.digests()) == 1


def test_warning_and_dose_reminder_are_not_deferred(tmp_path):
    s, trace = _replay(tmp_path, "digest")
    assert not any(r["event_id"] in ("DG3", "DG5") for r in s.store.digest_rows())
    dg5 = next(r for r in s.rows if r["event"] == "DG5")
    assert dg5["actual"] == "notify" and dg5["gate"] == "skip"               # reminder at 06:30 as always


def test_nothing_queued_nothing_sent(tmp_path):
    s, trace = _replay(tmp_path, "digest_empty")
    assert s.store.digest()["on"] and s.store.digest_rows() == []
    s.finish_day()
    assert not _records(trace, "digest") and s.digests == []
    assert s.digest_rows([]) == []


def test_end_of_track_delivers_the_rest_at_its_digest_time(tmp_path):
    s, trace = _replay(tmp_path, "digest")
    assert len(_records(trace, "digest")) == 1 and len(s.store.digest_pending()) == 1   # DG6's info is waiting
    s.finish_day()
    last = _records(trace, "digest")[-1]
    assert last["at"] == "2026-12-11T21:00" and last["count"] == 1 and s.store.digest_pending() == []


def test_digest_time_boundaries(tmp_path):
    st = StateStore(tmp_path / "s.db")
    st.set_profile(digest={"on": True, "at": "21:00"})
    assert st.digest_due("2026-12-10T20:59") == "2026-12-10T21:00"
    assert st.digest_due("2026-12-10T21:00") == "2026-12-11T21:00"            # strictly after
    assert st.digest_due("2026-12-10T23:30") == "2026-12-11T21:00"
    st.set_profile(digest={"on": True, "at": "bad"})
    assert st.digest()["at"] == "21:00"                                       # an unreadable time falls back


def test_a_late_event_gets_one_digest_per_due_time(tmp_path):
    s = Session({"id": "t", "profile": {"digest": {"on": True, "at": "21:00"}}, "events": []}, DG["persona"],
                RuleBasedChatModel(), tmp_path, Trace(None))
    s.store.digest_enqueue("a", "2026-12-10T10:00", "첫째", [])
    s.store.digest_enqueue("b", "2026-12-10T22:00", "둘째", ["질문?"])
    s.tick("2026-12-10T20:00")
    assert s.digests == []
    s.handle({"id": "x", "type": "dose_due", "at": "2026-12-12T08:00"})       # two days later
    assert [(d["at"], d["count"]) for d in s.digests] == [("2026-12-10T21:00", 1), ("2026-12-11T21:00", 1)]
    assert "물어볼 질문: 질문?" in s.digests[1]["message"]


def test_revert_drops_the_waiting_info_message(tmp_path):
    s, trace = _replay(tmp_path, "digest", upto="DG2-ok")
    s.handle({"id": "u", "type": "revert", "target": "DG1", "at": "2026-12-10T12:00"})
    assert [r["event_id"] for r in s.store.digest_pending()] == ["DG2"]
    row = next(r for r in s.rows if r["event"] == "u")
    assert "요약으로 미뤄 둔 알림 1건은 보내지 않음" in row["gate_reason"] and "이미 보낸" not in row["gate_reason"]


def test_turning_it_off_sends_what_waits_and_turning_on_retimes(tmp_path):
    s, trace = _replay(tmp_path, "digest", upto="DG2-ok")
    s.set_digest({"on": True, "at": "20:00"}, "2026-12-10T12:00")
    assert {r["due"] for r in s.store.digest_pending()} == {"2026-12-10T20:00"}
    s.set_digest({"on": False}, "2026-12-10T12:30")
    (d,) = _records(trace, "digest")
    assert d["at"] == "2026-12-10T12:30" and d["count"] == 2 and not s.store.digest_pending()
    assert s.store.digest()["on"] is False


def test_fixture_replays_with_stub_and_scores_the_digests(tmp_path):
    rows = run_once(DG, RuleBasedChatModel(), tmp_path)
    assert not [(r["track"], r["event"], r["why"]) for r in rows if not r["pass"]]
    dig = [(r["track"], r["event"], r["digest"]["at"], r["digest"]["count"]) for r in rows if r["type"] == "digest"]
    assert dig == [("digest", "digest#1", "2026-12-10T21:00", 2), ("digest", "digest#2", "2026-12-11T21:00", 1)]
    assert not [r for r in rows if r["type"] == "digest" and r["track"] != "digest"]      # off twin and empty: none


def test_scoring_fails_when_the_digest_is_wrong(tmp_path):
    rows = run_once(DG, RuleBasedChatModel(), tmp_path)
    row = next(r for r in rows if r["event"] == "digest#1")
    for exp, text in (({"lines": 3}, "줄 수"), ({"at": "2026-12-10T20:00"}, "시각"), ({"excludes_events": ["DG1"]}, "DG1가 들어감"),
                      ({"includes_events": ["DG3"]}, "DG3 없음"), ({"action": "(예상 안 한 요약)"}, "행동")):
        ok, why = score({**row, "expect": {**row["expect"], **exp}})
        assert not ok and any(text in w for w in why), (exp, why)
    miss = {**row, "digest": None, "actual": "(발생 안 함)"}
    assert not score(miss)[0]
    unexpected = _track("digest_empty")
    assert "digests" not in unexpected                                        # none expected: a digest would fail


def test_eval_compare_runs_on_the_digest_fixture():
    res = compare(ROOT / "fixtures" / "scenario_digest.json", [])
    assert res["n_events"] > 0 and all(s["aggregate"]["n"] == res["n_events"] for s in res["systems"].values())


def test_eval_compare_scores_the_agent_runs_digests(tmp_path):
    from agent.run import main
    from eval.compare import render
    assert main(["--replay", str(ROOT / "fixtures" / "scenario_digest.json"), "--model", "stub", "--out", str(tmp_path / "run")]) == 0
    res = compare(ROOT / "fixtures" / "scenario_digest.json", [tmp_path / "run"])
    rows = res["digests"]["run"]
    assert [(r["event"], r["at"], r["lines"], r["pass"]) for r in rows] == [
        ("digest#1", "2026-12-10T21:00", 2, True), ("digest#2", "2026-12-11T21:00", 1, True)]
    assert "요약(digest) 채점" in render(res)


def test_record_view_shows_the_digest_bubble_and_the_deferral(tmp_path):
    run_once(DG, RuleBasedChatModel(), tmp_path)
    trace = views.read_trace(tmp_path / "trace.jsonl")
    built = {s["key"]: s for s in views.build_steps(trace)}
    dg = built["digest/digest@2026-12-10T21:00"]
    assert dg["mark"] == "요약" and dg["type_label"] == "오늘의 요약" and dg["digest"]["count"] == 2
    assert dg["at"] == "2026-12-10T21:00" and dg["decider"].startswith("규칙")
    assert built["digest/DG1"]["deferred"][0]["note"] == "요약으로 미룸 (21:00)"
    assert "deferred" not in built["digest/DG3"] and "deferred" not in built["digest_off/DN1"]


def test_web_live_toggle_and_digest_arrives_with_the_clock(tmp_path):
    app = App("stub", out_root=tmp_path)
    v = app.post("/api/live/start", {"track": "digest_off"})
    assert v["digest"] == {"on": False, "at": "21:00"}
    with pytest.raises(ApiError):
        app.post("/api/live/digest", {"on": True, "at": "25:61"})
    v = app.post("/api/live/digest", {"on": True, "at": "21:00"})
    assert v["digest"]["on"] and v["steps"][-1]["type"] == "profile" and "요약 받기 → 켬 21:00" in v["steps"][-1]["text"]
    v = app.post("/api/live/next", {})                                       # DN1 proposal waits
    assert v["pending"]["event"] == "DN1"
    v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    assert v["digest_pending"] == 1 and v["steps"][-1]["type"] == "user_decision"
    dn1 = next(s for s in v["steps"] if s["id"] == "DN1")
    assert dn1["deferred"][0]["note"] == "요약으로 미룸 (21:00)"
    v = app.post("/api/live/clock", {"at": "2026-12-10T21:05"})
    dg = [s for s in v["steps"] if s["type"] == "digest"]
    assert len(dg) == 1 and dg[0]["digest"]["count"] == 1 and v["digest_pending"] == 0
    v = app.post("/api/live/digest", {"on": False})                           # off with nothing waiting: nothing sent
    assert len([s for s in v["steps"] if s["type"] == "digest"]) == 1 and not v["digest"]["on"]


def test_record_view_of_the_haiku_run_shows_the_digest_and_the_deferral():
    from agent.web.server import run_view
    v = run_view("runs/digest_haiku")
    steps = {s["key"]: s for s in v["steps"]}
    dg = steps["digest/digest@2026-12-10T21:00"]
    assert dg["mark"] == "요약" and dg["type_label"] == "오늘의 요약" and dg["digest"]["count"] == 2
    assert dg["digest"]["message"].startswith("오늘의 요약 · 급하지 않은 안내 2건")
    assert steps["digest/DG1"]["deferred"][0]["note"] == "요약으로 미룸 (21:00)"
    assert "deferred" not in steps["digest/DG3"] and "deferred" not in steps["digest_off/DN1"]
    assert steps["digest/digest@2026-12-11T21:00"]["digest"]["count"] == 1


def test_web_live_end_of_track_flushes_the_digest(tmp_path):
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "digest_off"})
    app.post("/api/live/digest", {"on": True, "at": "21:00"})
    v = app.post("/api/live/next", {})
    for _ in range(12):                                         # answer every card, walk to the end of the track
        if v["pending"]:
            v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
        elif v["remaining"]:
            v = app.post("/api/live/next", {})
        else:
            break
    assert v["remaining"] == 0 and v["pending"] is None
    dg = [s for s in v["steps"] if s["type"] == "digest"]
    assert len(dg) == 1 and dg[0]["digest"]["count"] >= 1 and v["digest_pending"] == 0     # delivered, same bubble as replay
    assert dg[0]["at"].endswith("21:00")
    with pytest.raises(ApiError):                                # nothing more to do, nothing more waits
        app.post("/api/live/next", {})


def test_web_live_advancing_past_the_end_flushes_a_digest_switched_on_late(tmp_path):
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "digest_off"})
    v = app.post("/api/live/next", {})
    for _ in range(12):
        if v["pending"]:
            v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
        elif v["remaining"]:
            v = app.post("/api/live/next", {})
        else:
            break
    assert v["remaining"] == 0 and not [s for s in v["steps"] if s["type"] == "digest"]   # digest was off: all sent at once


def test_web_live_turning_the_digest_off_delivers_what_waits_right_away(tmp_path):
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "digest_off"})
    app.post("/api/live/digest", {"on": True, "at": "21:00"})
    app.post("/api/live/next", {})
    v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    assert v["digest_pending"] == 1 and not [s for s in v["steps"] if s["type"] == "digest"]
    v = app.post("/api/live/digest", {"on": False})
    dg = [s for s in v["steps"] if s["type"] == "digest"]
    assert len(dg) == 1 and dg[0]["digest"]["count"] == 1 and v["digest_pending"] == 0
    assert dg[0]["at"] and not v["digest"]["on"]
