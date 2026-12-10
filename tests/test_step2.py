"""Step 2: dose reminders / intake records / stock / stock_low / refill / prescription end. No API key."""
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agent import gate
from agent.run import run_once
from agent.state import StateStore
from agent.stub_model import RuleBasedChatModel
from agent.tools import Context, build_restore, make_tools, open_kb

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "fixtures" / "scenario_step2.json").read_text(encoding="utf-8"))
LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
LEVO_SEQ, IRON = "197400278", "20172880193513"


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
    s.add_prescription(event_id="setup", item_seq=LEVO_SEQ, name="씬지로이드정0.1밀리그램", atc="H03AA01", ingredients=[],
                       per_dose=1, slots=["아침 식전"], days=7, start="2026-12-10", raw_text="",
                       received_at="2026-12-09T18:00")
    return s


def ev(id_, type_, at, **kw):
    return {"id": id_, "type": type_, "at": at, **kw}


# --- state / gate ------------------------------------------------------------------------------------------------

def test_prescription_times_enter_schedule_when_recorded(store):
    assert {"kind": "medicine", "ref": LEVO_SEQ, "time": "06:30"}.items() <= next(
        e for e in store.schedule() if e["kind"] == "medicine").items()


def test_taken_before_reminder_skips_it_and_decrements(store):
    r = gate.decide(ev("T", "dose_taken", "2026-12-10T06:05"), store)
    assert r.route == "skip" and r.action == "skip" and r.detail["slot"] == "2026-12-10T06:30"
    assert store.stock(LEVO_SEQ, "2026-12-10T06:05")["remaining"] == 6
    due = gate.decide(ev("D", "dose_due", "2026-12-10T06:30"), store)
    assert due.action == "skip" and due.detail["reminded"] == [] and "06:05" in due.reason
    # a second "먹었어" for the same slot does not count twice
    again = gate.decide(ev("T2", "dose_taken", "2026-12-10T06:20"), store)
    assert again.detail["duplicate"] and store.stock(LEVO_SEQ, "2026-12-10T06:20")["remaining"] == 6


def test_reminder_when_not_taken_and_paused_supplement_excluded(store):
    assert gate.decide(ev("D", "dose_due", "2026-12-10T06:30"), store).action == "notify"
    store.set_supplement_active(store.supplement(IRON)["id"], False, "test", "X")
    r = gate.decide(ev("D2", "dose_due", "2026-12-10T07:30"), store)
    assert r.action == "skip" and r.detail["skipped"][0]["ref"] == IRON and "쉬는 중" in r.reason


def test_missed_record_makes_stock_unknown_and_never_fires(store):
    store.set_profile(stock_low_days=10)          # would fire on any known count
    r = gate.decide(ev("T", "dose_taken", "2026-12-11T06:30"), store)   # 12-10 slot has no record
    st = r.detail["stock"][LEVO_SEQ]
    assert st["status"] == "unknown" and st["remaining"] is None and st["missing_records"] == ["2026-12-10T06:30"]
    assert r.followups == [] and "모름" in r.reason


def test_stock_low_fires_once_per_fill(store):
    fired = []
    for i, day in enumerate(["10", "11"]):
        fired += gate.decide(ev(f"T{i}", "dose_taken", f"2026-12-{day}T06:30"), store).followups
    assert [f["stock"]["remaining"] for f in fired] == [5]
    f = fired[0]
    assert f["type"] == "stock_low" and f["item_seq"] == LEVO_SEQ
    assert f["stock"]["last_dose_on"] == "2026-12-16" and f["stock"]["runs_out_on"] == "2026-12-17"
    assert gate.decide(ev("T3", "dose_taken", "2026-12-12T06:30"), store).followups == []


def _add(store, seq, atc, days, start="2026-12-10", eid="S"):
    store.add_prescription(event_id=eid, item_seq=seq, name=f"약 {seq}", atc=atc, ingredients=[], per_dose=1,
                           slots=["아침 식후"], days=days, start=start, raw_text="", received_at="2026-12-09T18:00")


@pytest.mark.parametrize("atc,days", [("J01MA02", 5), ("N02BE01", 3), ("M01AE01", 7), ("A02BC01", 14)])
def test_finished_course_never_fires_stock_low(store, atc, days):
    _add(store, "X", atc, days)
    slot = next(e["time"] for e in store.schedule() if e["ref"] == "X")
    r = gate.decide(ev("T", "dose_taken", f"2026-12-10T{slot}"), store)
    st = r.detail["stock"]["X"]
    assert st["status"] == "known" and st["refill"] is False
    assert all(f["item_seq"] != "X" for f in r.followups) and "재처방 대상 아님" in r.reason


@pytest.mark.parametrize("atc,days,fills,why", [
    ("B01AA03", 7, 1, "와파린"),          # whitelisted even on a short first fill
    ("A02BC01", 30, 1, "30일분"),         # not listed, but a long fill
    ("A02BC01", 7, 2, "2번"),             # not listed, but received again
])
def test_kept_up_medicine_gets_refill(store, atc, days, fills, why):
    for i in range(fills):
        _add(store, "Y", atc, days, start=f"2026-12-{10 + 7 * i}", eid=f"F{i}")
    st = store.stock("Y", "2026-12-09T20:00")
    assert st["refill"] is True and why in st["refill_basis"]


def test_whitelist_covers_demo_chronic_drugs_only():
    from agent.chronic import chronic_class
    assert chronic_class("H03AA01") and chronic_class("B01AA03")
    assert not chronic_class("N02BE01") and not chronic_class("J01MA02")


def test_threshold_is_configurable(store):
    store.set_profile(stock_low_days=3)
    assert gate.decide(ev("T", "dose_taken", "2026-12-10T06:30"), store).followups == []


def test_prescription_end_quiet_and_with_paused(store):
    r = gate.decide(ev("E", "prescription_ended", "2026-12-16T21:00", item_seq=LEVO_SEQ), store)
    assert r.route == "skip" and "알릴 것 없음" in r.reason
    assert not any(e["kind"] == "medicine" for e in store.schedule())


def test_prescription_end_routes_to_agent_and_restore_draft(store, kb):
    rx = store.prescriptions()[0]
    store.set_supplement_active(store.supplement(IRON)["id"], False, "처방 끝까지", rx["event_id"])
    store.set_schedule([e if e["kind"] == "medicine" else {**e, "time": "12:00"} for e in store.schedule()])
    r = gate.decide(ev("E", "prescription_ended", "2026-12-16T21:00", item_seq=LEVO_SEQ), store)
    assert r.route == "agent" and r.detail["paused"][0]["id"] == store.supplement(IRON)["id"]
    ctx = Context(store, kb)
    ctx.start_event("E", "2026-12-16T21:00", "prescription_ended", r.detail)
    plan = build_restore(ctx)
    assert plan["changes"] == [{"report_no": IRON, "name": plan["changes"][0]["name"], "from": ["12:00"], "to": ["07:30"]}]
    tools = {t.name: t for t in make_tools(ctx)}
    tools["update_schedule"].invoke({"draft_id": plan["draft_id"], "summary": "복원"})
    tools["resume_supplement"].invoke({"supplement_id": store.supplement(IRON)["id"]})
    assert store.supplement_times() == {IRON: ["07:30"]} and store.supplement(IRON)["active"]


def test_refill_reminder_tool(store, kb):
    ctx = Context(store, kb)
    ctx.start_event("S", "2026-12-12T06:30", "stock_low", {"item_seq": LEVO_SEQ})
    tools = {t.name: t for t in make_tools(ctx)}
    st = json.loads(tools["stock_status"].invoke({}))
    assert st["status"] == "unknown"              # 12-10, 12-11 not recorded in this store
    assert json.loads(tools["create_refill_reminder"].invoke({"date": "2026-12-14", "note": "n"}))["created"]
    assert store.refills(LEVO_SEQ)[0]["kind"] == "reminder"


# --- full replay -------------------------------------------------------------------------------------------------

def test_replay_step2_all_pass(tmp_path):
    rows = run_once(FIXTURE, RuleBasedChatModel(), tmp_path)
    failed = [(r["track"], r["event"], r["why"]) for r in rows if not r["pass"]]
    assert not failed, failed
    events = [r["event"] for r in rows]
    assert "S8>stock_low" in events and "S9>stock_low" in events and "D6-taken>stock_low" not in events
    for r in rows:                                  # every quiet outcome carries a reason
        if r.get("actual") in ("skip", "silent"):
            assert (r.get("conclusion") or {}).get("reason"), r["event"]
    gate_only = {r["event"] for r in rows if r["gate"] == "skip"}
    trace = [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    assert not [t for t in trace if t["type"] == "tool_call" and t["event_id"] in gate_only]   # no LLM on gate events


class EagerRefillModel(RuleBasedChatModel):
    """Ignores the registered refill and creates a reminder anyway: the policy must refuse it and it must fail."""

    def _stock_low(self, results):
        if "stock_status" in results and "create_refill_reminder" not in results and "conclude" not in results:
            return AIMessage(content="", tool_calls=[self._call("create_refill_reminder", date="2026-12-12", note="x")])
        return super()._stock_low(results)


def test_policy_blocks_refill_reminder_when_already_registered(tmp_path):
    track = next(t for t in FIXTURE["tracks"] if t["id"] == "S9")
    rows = run_once({**FIXTURE, "tracks": [track]}, EagerRefillModel(), tmp_path)
    sl = next(r for r in rows if r["event"] == "S9>stock_low")
    assert sl["policy_rejects"] == ["create_refill_reminder"] and not sl["pass"]


def test_unexpected_or_missing_followup_fails(tmp_path):
    track = json.loads(json.dumps(next(t for t in FIXTURE["tracks"] if t["id"] == "S9")))
    del track["events"][1]["followups"]                                  # now the fired stock_low is unexpected
    rows = run_once({**FIXTURE, "tracks": [track]}, RuleBasedChatModel(), tmp_path / "a")
    assert not next(r for r in rows if r["event"] == "S9>stock_low")["pass"]
    track2 = json.loads(json.dumps(next(t for t in FIXTURE["tracks"] if t["id"] == "S9")))
    track2["profile"] = {}
    track2["events"][1]["followups"]["stock_low"]["expect"] = {"action": "silent"}
    track2["setup"]["prescriptions"][0]["days"] = 30                     # 29 left: must not fire
    rows = run_once({**FIXTURE, "tracks": [track2]}, RuleBasedChatModel(), tmp_path / "b")
    miss = next(r for r in rows if r["event"] == "S9>stock_low")
    assert miss["actual"] == "(발생 안 함)" and not miss["pass"]
