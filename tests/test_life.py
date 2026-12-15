"""Daily rhythm (personalization, fixtures/scenario_life.json): a track's `life` override is merged over the persona's,
the same prescription gets a different schedule for a different day, and `life_changed` moves the medicine times and
lets the existing re-check decide (new spacing problem → follow-up proposal, nothing new → quiet with the reason)."""
import json
from pathlib import Path

import pytest

from agent import gate
from agent.run import Session, run_once
from agent.state import StateStore, Trace
from agent.stub_model import RuleBasedChatModel
from agent.tools import open_kb
from agent.web.server import App, ApiError, run_view
from eval.compare import compare

ROOT = Path(__file__).resolve().parents[1]
LIFE = json.loads((ROOT / "fixtures" / "scenario_life.json").read_text(encoding="utf-8"))
IRON, CALCIUM = "20172880193513", "200400200061000"


def _track(tid):
    return next(t for t in LIFE["tracks"] if t["id"] == tid)


def _session(tmp_path, profile, events=()):
    tr = {"id": "t", "profile": profile, "events": list(events)}
    tmp_path.mkdir(parents=True, exist_ok=True)
    return Session(tr, LIFE["persona"], RuleBasedChatModel(), tmp_path, Trace(None))


def _times(store):
    return {(e["kind"], e["ref"]): e["time"] for e in store.schedule()}


def test_life_override_merges_over_persona_and_schedule_override(tmp_path):
    s = _session(tmp_path, {"life": {"wake": "08:00", "breakfast": "08:30"}, "schedule": {IRON: ["09:00"]}})
    assert s.store.life() == {"wake": "08:00", "breakfast": "08:30", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
    assert s.store.supplement_times() == {IRON: ["09:00"]} and s.setup_times == {IRON: ["09:00"]}
    plain = _session(tmp_path / "p", {})
    assert plain.store.life() == LIFE["persona"]["life"]                      # no override: the persona's day


def test_slot_times_follow_the_day(tmp_path):
    early, late = _session(tmp_path / "a", {}), _session(tmp_path / "b", _track("P2")["profile"])
    from agent.state import slot_to_time
    assert slot_to_time("아침 식전", early.store.life()) == "06:30"
    assert slot_to_time("아침 식전", late.store.life()) == "09:00"


def test_p2_and_main_get_different_times_for_the_same_prescription(tmp_path):
    rows = run_once(LIFE, RuleBasedChatModel(), tmp_path)
    assert not [(r["event"], r["why"]) for r in rows if not r["pass"]]
    p2 = StateStore(tmp_path / "state_P2.db")
    main = StateStore(tmp_path / "state_life_change.db")                      # same S1 text, standard day (before LC2)
    levo = lambda st, v: next(e["time"] for e in st.schedule_at(v) if e["kind"] == "medicine")
    assert levo(p2, p2.schedule_version()) == "09:00" and levo(main, 3) == "06:30"
    by = lambda st, v, ref: next(e["time"] for e in st.schedule_at(v) if e["ref"] == ref)
    assert (by(p2, p2.schedule_version(), IRON), by(p2, p2.schedule_version(), CALCIUM)) == ("14:00", "20:30")
    assert (by(main, 3, IRON), by(main, 3, CALCIUM)) == ("12:30", "19:00")


def _after_s1(tmp_path):
    """Standard day, S1 approved (schedule: medicine 06:30, iron 12:30, calcium 19:00)."""
    tr = _track("life_change")
    s = Session(dict(tr, events=[]), LIFE["persona"], RuleBasedChatModel(), tmp_path, Trace(None))
    for ev in tr["events"][:2]:
        s.handle(ev)
    return s


def test_life_changed_moves_medicine_and_proposes_when_a_spacing_problem_appears(tmp_path):
    s = _after_s1(tmp_path)
    assert _times(s.store)[("medicine", next(iter(m["ref"] for m in s.store.schedule() if m["kind"] == "medicine")))] == "06:30"
    s.handle({"id": "L2", "type": "life_changed", "at": "2026-12-14T08:00",
              "life": {"wake": "07:00", "breakfast": "09:30", "lunch": "13:00"},
              "followups": {"routine_check": {"expect": {"action": "propose"}}}})
    gate_row = s.rows[-2]
    assert gate_row["gate"] == "skip" and gate_row["gate_detail"]["undo"]["changed"]
    kinds = {c["kind"]: c for c in gate_row["gate_detail"]["undo"]["changes"]}
    assert kinds["medicine"]["before"] == "06:30" and kinds["medicine"]["after"] == "09:00"
    assert s.store.life()["breakfast"] == "09:30"
    med = next(e for e in s.store.schedule() if e["kind"] == "medicine")
    assert med["time"] == "09:00" and s.store.prescriptions()[0]["times"] == ["09:00"]
    fu = s.rows[-1]
    assert fu["event"] == "L2>routine_check" and fu["gate"] == "agent" and fu["attempted"] == ["update_schedule", "notify"]
    assert "철분" in fu["gate_reason"] and s.pending                          # approval-gated, nothing applied yet
    assert _times(s.store)[("supplement", IRON)] == "12:30"


def test_life_changed_small_shift_is_quiet_with_a_reason(tmp_path):
    s = _after_s1(tmp_path)
    n = len(s.rows)
    s.handle({"id": "L3", "type": "life_changed", "at": "2026-12-14T08:00", "life": {"breakfast": "07:30"}})
    row = s.rows[n]
    assert len(s.rows) == n + 1 and row["gate"] == "skip" and row["tokens"]["input"] == 0       # no follow-up, no LLM
    assert "약 시각만 바뀜" in row["gate_reason"] and "영양제 간격" in row["gate_reason"]
    assert "06:30 → 07:00" in row["gate_reason"]
    assert not s.pending


def test_life_changed_without_a_running_prescription_and_bad_input(tmp_path):
    s = _session(tmp_path, {})
    store = s.store
    ok = gate.decide({"id": "a", "type": "life_changed", "life": {"bed": "23:30"}}, store)
    assert ok.detail["undo"]["changed"] and "따라 옮길 약 시각 없음" in ok.reason and store.life()["bed"] == "23:30"
    again = gate.decide({"id": "b", "type": "life_changed", "life": {"bed": "23:30"}}, store)
    assert not again.detail["undo"]["changed"] and "이미 그 시각" in again.reason
    for bad, why in (({"wake": "25:00"}, "형식"), ({"wake": "abc"}, "형식"), ({"nap": "13:00"}, "알 수 없는"),
                     ({"bed": "06:00"}, "순서"), ({"breakfast": "06:00"}, "순서"), ({}, "바꿀 시각이 없어")):
        before = dict(store.life())
        r = gate.decide({"id": "c", "type": "life_changed", "life": bad}, store)
        assert r.route == "skip" and why in r.reason and store.life() == before, bad


def test_life_fixture_replays_with_stub(tmp_path):
    rows = run_once(LIFE, RuleBasedChatModel(), tmp_path)
    failed = [(r["track"], r["event"], r["why"]) for r in rows if not r["pass"]]
    assert not failed, failed
    assert [r["event"] for r in rows if r["type"] == "routine_check"] == ["LC2>routine_check"]   # LC3 stays quiet
    lc = {r["event"]: r for r in rows}
    assert lc["LC2"]["gate"] == "skip" and lc["LC3"]["gate"] == "skip" and lc["LC3"]["actual"] == "skip"


def test_eval_compare_runs_on_the_life_fixture():
    res = compare(ROOT / "fixtures" / "scenario_life.json", [])
    assert res["n_events"] == 5                                              # P2, LC1, LC2, LC2>routine_check, LC3
    assert all(s["aggregate"]["n"] == res["n_events"] for s in res["systems"].values())


def test_web_live_life_editor(tmp_path):
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "life_change"})
    app.post("/api/live/next", {})
    v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    assert v["life"]["breakfast"] == "07:00"
    with pytest.raises(ApiError):
        app.post("/api/live/life", {"life": {}})
    v = app.post("/api/live/life", {"life": {"wake": "07:00", "breakfast": "09:30", "lunch": "13:00"}})
    assert v["life"]["breakfast"] == "09:30" and v["pending"]["event"].endswith(">routine_check")
    st = next(s for s in v["steps"] if s["type"] == "life_changed")
    assert st["mark"] == "고침" and st["type_label"] == "생활 시간 바꿈" and "기상 07:00" in st["text"]
    assert {c["kind"] for c in st["undo"]["changes"]} == {"life", "medicine"}
    with pytest.raises(ApiError):                                            # an approval is waiting
        app.post("/api/live/life", {"life": {"bed": "23:30"}})
    v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    v = app.post("/api/live/life", {"life": {"breakfast": "09:00"}})
    quiet = v["steps"][-1]
    assert quiet["type"] == "life_changed" and "약 시각만 바뀜" in quiet["reason"] and v["pending"] is None
    assert v["current_state"]["life"]["breakfast"] == "09:00"


def test_time_move_keeps_stock_known_and_record_view_shows_life_changed(tmp_path):
    s = _after_s1(tmp_path)
    store = s.store
    seq = store.prescriptions()[0]["item_seq"]
    for d in ("10", "11", "12"):
        store.log_intake("medicine", seq, f"2026-12-{d}T06:35", f"2026-12-{d}T06:30")
    now = "2026-12-13T08:00"
    before = store.stock(seq, now)
    s.handle({"id": "L2", "type": "life_changed", "at": now, "life": {"wake": "07:00", "breakfast": "09:30", "lunch": "13:00"}})
    after = store.stock(seq, now)
    assert before["status"] == after["status"] == "known" and before["remaining"] == after["remaining"]
    assert after["times"] == ["09:00"]
    # a real gap is still a gap
    gap = store.stock(seq, "2026-12-14T16:00")
    assert gap["status"] == "unknown" and "2026-12-13T09:00" in gap["missing_records"]


def test_record_view_of_the_haiku_run_shows_life_changed():
    v = run_view("runs/life_haiku")
    steps = {s["id"]: s for s in v["steps"]}
    lc2, lc3 = steps["LC2"], steps["LC3"]
    assert lc2["type_label"] == "생활 시간 바꿈" and lc2["mark"] == "고침" and "기상 07:00" in lc2["text"]
    assert {c["kind"] for c in lc2["undo"]["changes"]} == {"life", "medicine"}
    assert "약 시각만 바뀜" in lc3["reason"] and lc3["mark"] == "고침"
    assert steps["LC2>routine_check"]["type_label"] == "재점검" and "생활 시간이 바뀌어" in steps["LC2>routine_check"]["text"]


# --- undo of a life change -----------------------------------------------------------------------------------------

LC2 = {"id": "L2", "type": "life_changed", "at": "2026-12-14T08:00", "life": {"wake": "07:00", "breakfast": "09:30", "lunch": "13:00"}}


def test_revert_life_change_restores_times_and_dose_times_and_withdraws_the_pending_proposal(tmp_path):
    s = _after_s1(tmp_path)
    life0, sched0, rx0 = dict(s.store.life()), _times(s.store), s.store.prescriptions()[0]["times"]
    s.handle(dict(LC2))
    assert s.pending and s.pending["row"]["event"] == "L2>routine_check" and s.store.life()["breakfast"] == "09:30"
    n = len(s.rows)
    s.handle({"id": "U1", "type": "revert", "at": "2026-12-14T08:05", "target": "L2"})
    row = next(r for r in s.rows[n:] if r["event"] == "U1")
    changes = row["gate_detail"]["undo"]["changes"]
    assert any(c["what"] == "생활 시간" and "아침 09:30" in c["before"] and "아침 07:00" in c["after"] for c in changes)
    assert s.store.life() == life0 and _times(s.store) == sched0 and s.store.prescriptions()[0]["times"] == rx0
    assert "승인 전이라 거둠" in row["gate_reason"] and not s.pending                  # proposal withdrawn, held
    held = [d for d in s.store.decisions() if d["event_id"] == "L2>routine_check"]
    assert held and all(d["decision"] == "reject" for d in held)
    assert _times(s.store)[("supplement", IRON)] == "12:30"                              # nothing of it was applied
    s.handle({"id": "U2", "type": "revert", "at": "2026-12-14T08:06", "target": "L2"})   # twice: already undone
    assert "이미 되돌림" in s.rows[-1]["gate_reason"] and s.store.life() == life0
    s.handle({"id": "U3", "type": "revert", "at": "2026-12-14T08:07", "target": "U1"})   # undo the undo: re-applied
    assert s.store.life()["breakfast"] == "09:30" and s.store.prescriptions()[0]["times"] == ["09:00"]


def test_revert_life_change_after_the_proposal_was_approved_keeps_the_approved_change(tmp_path):
    s = _after_s1(tmp_path)
    life0 = dict(s.store.life())
    s.handle(dict(LC2))
    s._decide({"id": "L2-ok", "type": "user_decision", "at": "2026-12-14T08:01", "decisions": {"*": "approve"}})
    moved = _times(s.store)[("supplement", IRON)]
    assert moved != "12:30"
    s.handle({"id": "U1", "type": "revert", "at": "2026-12-14T08:05", "target": "L2"})
    r = s.rows[-1]
    assert s.store.life() == life0 and s.store.prescriptions()[0]["times"] == ["06:30"]
    assert _times(s.store)[("supplement", IRON)] == moved                              # approved fix is its own change
    assert "L2>routine_check" in r["gate_reason"] and "그대로 둠" in r["gate_reason"]
    s.handle({"id": "U2", "type": "revert", "at": "2026-12-14T08:06", "target": "L2>routine_check"})
    assert _times(s.store)[("supplement", IRON)] == "12:30"                            # and can be undone separately


def test_revert_life_change_conflicts_when_a_later_change_edited_the_same_time(tmp_path):
    s = _after_s1(tmp_path)
    s.handle(dict(LC2))
    s._resolve(None)
    s.handle({"id": "L4", "type": "life_changed", "at": "2026-12-14T09:00", "life": {"breakfast": "09:45", "lunch": "13:30"}})
    s.handle({"id": "U1", "type": "revert", "at": "2026-12-14T09:05", "target": "L2"})
    assert s.store.life()["breakfast"] == "09:45"                                       # later change is not overwritten
    assert "뒤의 이벤트 L4" in s.rows[-1]["gate_reason"]
    s.handle({"id": "U2", "type": "revert", "at": "2026-12-14T09:06", "target": "L4"})
    assert s.store.life()["breakfast"] == "09:30"


def test_web_live_life_change_can_be_undone_even_while_its_proposal_waits(tmp_path):
    app = App("stub", out_root=tmp_path)
    app.post("/api/live/start", {"track": "life_change"})
    app.post("/api/live/next", {})
    v = app.post("/api/live/decide", {"decisions": {"*": "approve"}})
    life0 = dict(v["life"])
    v = app.post("/api/live/life", {"life": {"wake": "07:00", "breakfast": "09:30", "lunch": "13:00"}})
    lc = next(s for s in v["steps"] if s["type"] == "life_changed")
    assert v["pending"]["event"] == f"{lc['id']}>routine_check"
    v = app.post("/api/live/revert", {"target": lc["id"]})                              # allowed: it withdraws that proposal
    assert v["life"] == life0 and v["pending"] is None
    back = v["steps"][-1]
    assert back["type"] == "revert" and back["mark"] == "되돌림" and "생활 시간" in back["reason"]
    v = app.post("/api/live/life", {"life": {"wake": "07:00", "breakfast": "09:30", "lunch": "13:00"}})
    assert v["pending"]                                                                  # proposal again
    with pytest.raises(ApiError):                                                        # a revert of something else is blocked
        app.post("/api/live/revert", {"target": "somewhere-else"})
