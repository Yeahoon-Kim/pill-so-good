"""User corrections (undo): dose_untaken, stock_set, revert, supplement_set, prescription_cancel. Rule gate only, no key."""
import json
from pathlib import Path

import pytest

from agent import gate
from agent.run import run_once
from agent.state import StateStore
from agent.stub_model import RuleBasedChatModel
from agent.tools import open_kb

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "fixtures" / "scenario_undo.json").read_text(encoding="utf-8"))
LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
LEVO, IRON = "197400278", "20172880193513"


@pytest.fixture(scope="module")
def kb():
    conn = open_kb()
    yield conn
    conn.close()


@pytest.fixture
def store(kb):
    s = StateStore()
    s.set_profile(age=55, sex="F", life=LIFE, notify_level="include_info")
    names = dict(kb.execute("select report_no, name from products"))
    s.add_supplement(IRON, names[IRON], "철분")
    s.set_schedule([{"kind": "supplement", "ref": IRON, "name": names[IRON], "time": "07:30"}])
    s.add_prescription(event_id="setup", item_seq=LEVO, name="씬지로이드정0.1밀리그램", atc="H03AA01", ingredients=[],
                       per_dose=1, slots=["아침 식전"], days=10, start="2026-12-10", raw_text="",
                       received_at="2026-12-09T18:00")
    return s


def run(store, id_, type_, at="2026-12-10T12:00", **kw):
    """What agent.run.Session does: the gate decides inside acting(event)."""
    with store.acting(id_, "gate"):
        return gate.decide({"id": id_, "type": type_, "at": at, **kw}, store)


def iron_times(store):
    return store.supplement_times().get(IRON)


# --- 먹었어 취소 -------------------------------------------------------------------------------------------------------

def test_untake_nothing_to_undo(store):
    r = run(store, "U", "dose_untaken", "2026-12-10T06:00")
    assert r.route == "skip" and r.action == "skip" and not r.detail["undo"]["changed"] and "없어" in r.reason


def test_untake_latest_press_then_take_again(store):
    run(store, "T1", "dose_taken", "2026-12-10T06:35")
    assert store.stock(LEVO, "2026-12-10T06:40")["remaining"] == 9
    r = run(store, "U1", "dose_untaken", "2026-12-10T06:40")          # no ref/slot: the latest "먹었어"
    assert r.detail["undo"]["changed"] and r.detail["removed"][0]["event_id"] == "T1"
    assert store.stock(LEVO, "2026-12-10T06:40")["remaining"] == 10 and store.intakes() == []
    run(store, "T2", "dose_taken", "2026-12-10T06:45")                 # re-entering works normally
    assert store.stock(LEVO, "2026-12-10T06:50")["remaining"] == 9
    assert run(store, "U2", "dose_untaken", "2026-12-10T06:50", ref="T1").detail["undo"]["changed"] is False


def test_untake_past_slot_makes_stock_unknown_again(store):
    run(store, "T1", "dose_taken", "2026-12-10T06:35")
    r = run(store, "U", "dose_untaken", "2026-12-11T12:00", slot="2026-12-10T06:30")
    st = r.detail["stock"][LEVO]
    assert st["status"] == "unknown" and "2026-12-10T06:30" in st["missing_records"]
    assert r.followups == []


def test_untake_filters_items(store):
    run(store, "T1", "dose_taken", "2026-12-10T07:30")                  # iron 07:30 (levo 06:30 also within 3 h)
    recs = store.intakes()
    r = run(store, "U", "dose_untaken", "2026-12-10T07:40", items=["씬지로이드"])
    assert all(x["ref"] == LEVO for x in r.detail.get("removed", []))
    assert len(store.intakes()) == len(recs) - len(r.detail.get("removed", []))


# --- 남은 개수 고치기 -------------------------------------------------------------------------------------------------

def test_stock_set_replaces_unknown_history(store):
    run(store, "T", "dose_taken", "2026-12-12T06:35")                   # 12-10, 12-11 missing → unknown
    assert store.stock(LEVO, "2026-12-12T06:40")["status"] == "unknown"
    r = run(store, "C", "stock_set", "2026-12-12T07:00", item_seq=LEVO, count=7)
    assert r.detail["stock"][LEVO]["status"] == "known" and r.detail["stock"][LEVO]["remaining"] == 7
    # a late "먹었어" for a slot before the count is not subtracted again; a dose after the count is
    run(store, "T-late", "dose_taken", "2026-12-12T08:00", slot="2026-12-11T06:30")
    assert store.stock(LEVO, "2026-12-12T08:00")["remaining"] == 7
    run(store, "T2", "dose_taken", "2026-12-13T06:35")
    assert store.stock(LEVO, "2026-12-13T06:40")["remaining"] == 6


def test_stock_set_low_fires_once_then_upward_does_not_block_a_real_low(store):
    r = run(store, "C1", "stock_set", "2026-12-10T05:00", item_seq=LEVO, count=3)
    assert [f["type"] for f in r.followups] == ["stock_low"]
    assert run(store, "T", "dose_taken", "2026-12-10T06:35").followups == []       # same basis: once
    up = run(store, "C2", "stock_set", "2026-12-10T08:00", item_seq="씬지로이드", count=7)
    assert up.followups == [] and up.detail["stock"][LEVO]["remaining"] == 7
    run(store, "T2", "dose_taken", "2026-12-11T06:35")                              # 6 left
    low = run(store, "T3", "dose_taken", "2026-12-12T06:35")                        # 5 left: a real low
    assert [f["stock"]["remaining"] for f in low.followups] == [5]
    assert gate.stock_low_key(low.followups[0]["stock"]).endswith(f"|adj{low.followups[0]['stock']['adjusted']['id']}")


def test_stock_set_bad_input(store):
    assert not run(store, "C", "stock_set", "2026-12-10T08:00", item_seq="없는약", count=3).detail["undo"]["changed"]
    assert not run(store, "C", "stock_set", "2026-12-10T08:00", item_seq=LEVO, count=-1).detail["undo"]["changed"]
    assert run(store, "C", "stock_set", None, item_seq=LEVO, count=3).reason.startswith("stock_set: 시각")


def test_revert_stock_set(store):
    run(store, "C", "stock_set", "2026-12-10T05:00", item_seq=LEVO, count=4)
    run(store, "R", "revert", "2026-12-10T05:01", target="C")
    assert store.stock(LEVO, "2026-12-10T05:02")["remaining"] == 10 and store.stock(LEVO, "2026-12-10T05:02")["adjusted"] is None


# --- 승인한 변경 되돌리기 ---------------------------------------------------------------------------------------------

def _approved_pause_and_move(store, eid="A"):
    """What an approved proposal does: tools run inside acting(event, 'write')."""
    with store.acting(eid, "write"):
        store.set_supplement_active(store.supplement(IRON)["id"], False, "처방 끝까지", eid)
        store.set_schedule([{**e, "time": "12:30"} if e["ref"] == IRON else e for e in store.schedule()])
        store.add_refill(LEVO, "reminder", "2026-12-15", "n", eid)
        store.mark("H03AA01", "pause", "approved", eid)
    store.record_decision(eid, "notify", {}, "approve", None, "user")


def test_revert_restores_state_and_says_notifications_stay(store):
    _approved_pause_and_move(store)
    r = run(store, "R", "revert", target="A")
    assert store.supplement(IRON)["active"] and iron_times(store) == ["07:30"] and store.refills() == []
    assert r.detail["undo"]["changed"] and "알림 1건은 되돌릴 수 없음" in r.reason
    assert all(row["status"] == "reverted" for row in store.notified_rows() if row["event_id"] == "A")
    again = run(store, "R2", "revert", target="A")                     # revert twice
    assert not again.detail["undo"]["changed"] and "이미 되돌림" in again.reason


def test_revert_conflict_keeps_later_change(store):
    with store.acting("A", "write"):
        store.set_schedule([{**e, "time": "12:00"} if e["ref"] == IRON else e for e in store.schedule()])
    with store.acting("B", "user"):
        store.set_schedule([{**e, "time": "13:00"} if e["ref"] == IRON else e for e in store.schedule()])
    r = run(store, "R", "revert", target="A")
    assert iron_times(store) == ["13:00"] and r.detail["undo"]["conflicts"][0]["changed_by"] == "B"
    assert "B에서 다시 바뀌어 그대로 둠" in r.reason
    run(store, "R2", "revert", target="B")
    assert iron_times(store) == ["12:00"]
    run(store, "R3", "revert", target="A")                              # no longer in conflict
    assert iron_times(store) == ["07:30"]


def test_revert_nonexistent_rejected_and_notify_only(store):
    assert "바뀐 상태가 없음" in run(store, "R", "revert", target="없음").reason
    store.record_decision("P", "pause_supplement", {}, "reject", None, "user")
    assert "거절한 제안" in run(store, "R2", "revert", target="P").reason
    store.record_decision("N", "notify", {}, "approve", None, "user")
    r = run(store, "R3", "revert", target="N")
    assert not r.detail["undo"]["changed"] and "되돌릴 수 없음" in r.reason


def test_revert_of_revert_redoes(store):
    _approved_pause_and_move(store)
    run(store, "R", "revert", target="A")
    run(store, "RR", "revert", target="R")
    assert not store.supplement(IRON)["active"] and iron_times(store) == ["12:30"] and len(store.refills()) == 1


def test_supplement_set_and_revert(store):
    assert not run(store, "S0", "supplement_set", supplement="없음", active=False).detail["undo"]["changed"]
    assert not run(store, "S0", "supplement_set", supplement="철분", active=True).detail["undo"]["changed"]
    r = run(store, "S1", "supplement_set", supplement="철분", active=False, time="20:00")
    assert len(r.detail["undo"]["changes"]) == 2 and not store.supplement(IRON)["active"] and iron_times(store) == ["20:00"]
    assert store.supplement(IRON)["paused_event"] == "S1"
    run(store, "R", "revert", target="S1")
    assert store.supplement(IRON)["active"] and iron_times(store) == ["07:30"]


# --- 처방 잘못 입력 취소 ----------------------------------------------------------------------------------------------

def test_prescription_cancel_then_reentry_is_checked_again(store):
    with store.acting("P1", "write"):            # agent recorded a prescription, then an approved change
        store.add_prescription(event_id="P1", item_seq="200502107", name="쿠파린정5밀리그램(와파린나트륨)", atc="B01AA03",
                               ingredients=[], per_dose=1, slots=["저녁 식후"], days=30, start="2026-12-10",
                               raw_text="", received_at="2026-12-10T09:00")
        store.set_supplement_active(store.supplement(IRON)["id"], False, "x", "P1")
        store.mark("B01AA03", "checked", "propose", "P1")
    text = "쿠파린정5밀리그램 1정 1일1회 저녁식후 30일분"
    assert run(store, "dup", "prescription_added", text=text).route == "skip"      # before cancel: S7 duplicate
    assert len([rx for rx in store.prescriptions() if rx["item_seq"] == "200502107"]) == 2   # dup recorded a refill
    r = run(store, "X", "prescription_cancel", target="P1")
    assert r.detail["undo"]["changed"] and store.supplement(IRON)["active"]
    run(store, "X2", "prescription_cancel", item_seq="200502107")                    # the refill the gate recorded
    assert not any(rx["item_seq"] == "200502107" for rx in store.prescriptions())
    assert not any(e["ref"] == "200502107" for e in store.schedule())
    again = run(store, "again", "prescription_added", text=text)
    assert again.route == "agent" and "다시 점검" in again.reason


def test_prescription_cancel_removes_records_and_can_be_reverted(store):
    run(store, "T", "dose_taken", "2026-12-10T06:35")
    r = run(store, "X", "prescription_cancel", item_seq=LEVO)
    assert r.detail["undo"]["changed"] and store.intakes() == [] and store.stock(LEVO, "2026-12-10T07:00") is None
    assert not any(e["kind"] == "medicine" for e in store.schedule())
    assert not run(store, "X2", "prescription_cancel", item_seq=LEVO).detail["undo"]["changed"]
    run(store, "R", "revert", target="X")                                           # the cancel itself was a mistake
    assert store.stock(LEVO, "2026-12-10T07:00")["remaining"] == 9
    assert any(e["kind"] == "medicine" for e in store.schedule())


# --- replay ------------------------------------------------------------------------------------------------------------

def test_replay_undo_all_pass(tmp_path):
    rows = run_once(FIXTURE, RuleBasedChatModel(), tmp_path)
    failed = [(r["track"], r["event"], r["why"]) for r in rows if not r["pass"]]
    assert not failed, failed
    undo_types = {"dose_untaken", "stock_set", "revert", "supplement_set", "prescription_cancel"}
    undo_rows = [r for r in rows if r["type"] in undo_types]
    assert len(undo_rows) >= 12 and all(r["gate"] == "skip" and r["tokens"]["input"] == 0 for r in undo_rows)
    trace = [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    ids = {r["event"] for r in undo_rows}
    assert not [t for t in trace if t["type"] == "tool_call" and t["event_id"] in ids]   # no LLM on undo events
    assert {t["event_id"] for t in trace if t["type"] == "gate"} >= ids                   # every one in the trace


# --- web live endpoints --------------------------------------------------------------------------------------------

def test_web_live_corrections(tmp_path):
    from agent.web.server import App, ApiError, run_view
    app = App("stub", out_root=tmp_path)
    v = app.post("/api/live/start", {"track": "undo-taken"})
    v = app.post("/api/live/next", {})                                       # UT1 먹었어
    v = app.post("/api/live/untake", {"ref": "UT1"})
    last = v["steps"][-1]
    assert last["type"] == "dose_untaken" and last["mark"] == "되돌림" and last["undo"]["changes"]
    assert next(s for s in v["current_state"]["stock"] if s["item_seq"] == LEVO)["remaining"] == 10
    v = app.post("/api/live/stock", {"item_seq": LEVO, "count": 8})
    assert v["steps"][-1]["mark"] == "고침" and v["current_state"]["stock"][0]["adjusted"]["count"] == 8
    v = app.post("/api/live/supplement", {"supplement": IRON, "active": False})
    assert not next(s for s in v["current_state"]["supplements"] if s["report_no"] == IRON)["active"]
    v = app.post("/api/live/revert", {"target": v["steps"][-1]["id"]})
    assert v["steps"][-1]["mark"] == "되돌림"
    assert next(s for s in v["current_state"]["supplements"] if s["report_no"] == IRON)["active"]
    v = app.post("/api/live/cancel", {"item_seq": LEVO})
    assert v["steps"][-1]["type"] == "prescription_cancel" and v["current_state"]["stock"] == []
    with pytest.raises(ApiError):
        app.post("/api/live/stock", {"item_seq": LEVO})                     # no count
    rec = run_view(v["run_dir"], (tmp_path,))                                # record mode reads the same steps
    assert [s["mark"] for s in rec["steps"] if s["type"] in ("dose_untaken", "stock_set", "revert")] == ["되돌림", "고침", "되돌림"]


def test_cancel_drops_stock_count_so_reentry_starts_fresh(store):
    run(store, "C", "stock_set", "2026-12-10T05:00", item_seq=LEVO, count=2)
    run(store, "X", "prescription_cancel", item_seq=LEVO)
    store.add_prescription(event_id="P2", item_seq=LEVO, name="씬지로이드정0.1밀리그램", atc="H03AA01", ingredients=[],
                           per_dose=1, slots=["아침 식전"], days=10, start="2026-12-10", raw_text="",
                           received_at="2026-12-10T05:30")
    st = store.stock(LEVO, "2026-12-10T05:40")
    assert st["adjusted"] is None and st["remaining"] == 10


def test_revert_when_later_event_already_restored_is_not_a_conflict(store):
    _approved_pause_and_move(store)
    run(store, "S", "supplement_set", supplement="철분", active=True)               # resumed by hand
    r = run(store, "R", "revert", target="A")
    assert r.detail["undo"]["conflicts"] == [] and store.supplement(IRON)["active"] and iron_times(store) == ["07:30"]
