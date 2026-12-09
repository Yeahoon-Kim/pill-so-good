"""State store, rule gate and tools: no LLM, no API key."""
import json

import pytest

from agent import gate
from agent.state import StateStore, match_name_of, slot_to_time
from agent.tools import Context, build_draft, conflicts, lookup_drug, make_tools, open_kb

LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
PERSONA = {"200700170351428": "종합비타민", "200600200081475": "오메가3", "200400200061000": "칼슘+비타민 D",
           "20172880193513": "철분"}
LEVO_SEQ, WARFARIN_SEQ = "197400278", "200502107"
IRON, CALCIUM, OMEGA3 = "20172880193513", "200400200061000", "200600200081475"


@pytest.fixture(scope="module")
def kb():
    conn = open_kb()
    yield conn
    conn.close()


@pytest.fixture
def ctx(kb):
    store = StateStore()
    store.set_profile(age=55, sex="F", life=LIFE, notify_level="include_info")
    names = dict(kb.execute("select report_no, name from products"))
    for no, slot in PERSONA.items():
        store.add_supplement(no, names[no], slot)
    store.set_schedule([{"kind": "supplement", "ref": no, "name": names[no], "time": "07:30"} for no in PERSONA])
    c = Context(store, kb)
    c.start_event("E1")
    return c


def mins(t):
    return int(t[:2]) * 60 + int(t[3:])


# --- state ------------------------------------------------------------------------------------------------------

def test_slot_to_time():
    assert slot_to_time("아침 식전", LIFE) == "06:30"
    assert slot_to_time("저녁 식후", LIFE) == "19:30"
    assert slot_to_time("점심", LIFE) == "12:00"
    assert slot_to_time("공복", LIFE) == "06:30"
    assert slot_to_time("취침 전", LIFE) == "22:30"
    assert slot_to_time("8:15", LIFE) == "08:15"


def test_match_name():
    assert match_name_of("씬지로이드정0.1밀리그램(레보티록신나트륨수화물)") == "씬지로이드"
    assert match_name_of("쿠파린정5밀리그램(와파린나트륨)") == "쿠파린"


def test_supp_hash_changes_when_paused_and_marks_follow_it(ctx):
    s = ctx.store
    h0 = s.supp_hash()
    s.mark("H03AA01", "notify", "approved", "E1")
    assert s.handled("H03AA01")
    s.set_supplement_active(s.supplement(OMEGA3)["id"], False, "test", "E1")
    assert s.supp_hash() != h0
    assert s.handled("H03AA01") == []                 # new supplement set: not handled yet
    assert s.handled("H03AA01", h0)


def test_schedule_versions_keep_history(ctx):
    s = ctx.store
    v = s.schedule_version()
    s.set_schedule([{"kind": "supplement", "ref": IRON, "name": "철분", "time": "12:30"}])
    assert s.schedule_version() == v + 1
    assert s.supplement_times() == {IRON: ["12:30"]}
    assert s.db.execute("select count(*) from schedule where version = ?", (v,)).fetchone()[0] == 4


# --- tools ------------------------------------------------------------------------------------------------------

def test_lookup_drug_forgives_strength_suffix(kb):
    assert lookup_drug(kb, "씬지로이드정0.1mg")[0]["item_seq"] == LEVO_SEQ
    assert lookup_drug(kb, "타이레놀정500mg")[0]["atc"] == "N02BE01"
    assert lookup_drug(kb, "x") == []


def test_conflicts_levothyroxine(ctx):
    r = conflicts(ctx, LEVO_SEQ)
    assert r["has_specific"] and r["drug"]["atc"] == "H03AA01"
    g = {x["ingredient"]: x for x in r["summary"]}
    assert g["iron"]["resolution"] == "spacing" and g["iron"]["spacing_hours"] == 4.0 and not g["iron"]["needs_consult"]
    assert g["calcium"]["resolution"] == "spacing" and g["calcium"]["official_hours"] is False
    assert g["calcium"]["needs_consult"]                # no official hours: engine 240 min + ask the pharmacist
    assert all(i["certainty"] in ("exact", "class") for i in r["items"])
    assert all(i["source"]["title"] for i in r["items"])
    assert r["ignored_general_or_supplement_only"] >= 1  # multivitamin 'any medicine' label line


def test_conflicts_warfarin_omega3_needs_consult(ctx):
    r = conflicts(ctx, WARFARIN_SEQ)
    g = {x["ingredient"]: x for x in r["summary"]}
    assert g["epa_dha"]["resolution"] == "consult" and g["epa_dha"]["level"] == "warn"
    assert "ODS_OMEGA3" in g["epa_dha"]["sources"]
    assert all(x["level"] not in ("warn", "critical") for k, x in g.items() if k != "epa_dha")


def test_conflicts_acetaminophen_is_silent(ctx, kb):
    seq = lookup_drug(kb, "타이레놀정500mg")[0]["item_seq"]
    r = conflicts(ctx, seq)
    assert r["has_specific"] is False and r["summary"] == []
    assert r["ignored_general_or_supplement_only"] >= 1
    assert not ctx.has_specific_conflict()


def test_draft_moves_iron_and_calcium_away_from_levothyroxine(ctx):
    ctx.store.add_prescription(event_id="E1", item_seq=LEVO_SEQ, name="씬지로이드정0.1밀리그램", atc="H03AA01",
                               ingredients=[], per_dose=1, slots=["아침 식전"], days=30, start="2026-12-10", raw_text="")
    plan = build_draft(ctx)
    assert plan["violations_now"] and plan["violations_after"] == []
    times = {e["ref"]: e["time"] for e in plan["entries"]}
    for ref in (IRON, CALCIUM):
        assert abs(mins(times[ref]) - mins("06:30")) >= 240
    assert {c["report_no"] for c in plan["changes"]} >= {IRON, CALCIUM}
    assert ctx.store.draft(plan["draft_id"]) == plan


def test_write_tools_mark_notified(ctx):
    tools = {t.name: t for t in make_tools(ctx)}
    conflicts(ctx, WARFARIN_SEQ)
    assert json.loads(tools["pause_supplement"].invoke({"supplement_id": ctx.store.supplement(OMEGA3)["id"],
                                                         "reason": "상담 전"}))["paused"]
    assert not ctx.store.supplement(OMEGA3)["active"]
    kinds = {r["kind"] for r in ctx.store.notified_rows()}
    assert "pause" in kinds
    tools["conclude"].invoke({"action": "propose", "reason": "r"})
    assert ctx.conclusion == {"action": "propose", "reason": "r"}


# --- gate -------------------------------------------------------------------------------------------------------

LEVO_TEXT = "[약국] 씬지로이드정0.1mg 1정 1일 1회 아침 식전 30일분"


def _record_levo(store):
    store.add_prescription(event_id="S1", item_seq=LEVO_SEQ, name="씬지로이드정0.1밀리그램(레보티록신나트륨수화물)",
                           atc="H03AA01", ingredients=[], per_dose=1, slots=["아침 식전"], days=30, start="2026-12-10",
                           raw_text=LEVO_TEXT)


def test_gate_new_drug_goes_to_agent(ctx):
    r = gate.decide({"id": "S1", "type": "prescription_added", "text": LEVO_TEXT}, ctx.store)
    assert r.route == "agent"


def test_gate_seen_but_unhandled_goes_to_agent(ctx):
    _record_levo(ctx.store)
    assert gate.decide({"id": "S7", "type": "prescription_added", "text": LEVO_TEXT}, ctx.store).route == "agent"


def test_gate_same_drug_same_supplements_is_skipped_and_refill_recorded(ctx):
    _record_levo(ctx.store)
    ctx.store.mark("H03AA01", "schedule", "approved", "S1")
    n = len(ctx.store.prescriptions(active_only=False))
    r = gate.decide({"id": "S7", "type": "prescription_added", "at": "2027-01-08T10:00", "text": LEVO_TEXT}, ctx.store)
    assert r.route == "skip" and "S1" in r.reason
    assert len(ctx.store.prescriptions(active_only=False)) == n + 1
    assert r.detail["refill_end"] == "2027-02-06"


def test_gate_rejected_proposal_is_not_asked_again(ctx):
    _record_levo(ctx.store)
    ctx.store.mark("H03AA01", "pause", "rejected", "S1")
    assert gate.decide({"id": "X", "type": "prescription_added", "text": LEVO_TEXT}, ctx.store).route == "skip"


def test_gate_supplement_change_rechecks(ctx):
    _record_levo(ctx.store)
    ctx.store.mark("H03AA01", "schedule", "approved", "S1")
    ctx.store.set_supplement_active(ctx.store.supplement(IRON)["id"], False, "t", "S1")
    assert gate.decide({"id": "X", "type": "prescription_added", "text": LEVO_TEXT}, ctx.store).route == "agent"


def test_gate_later_steps_are_skipped_with_reason(ctx):
    r = gate.decide({"id": "D", "type": "dose_taken"}, ctx.store)
    assert r.route == "skip" and r.reason


def test_supplement_lookup_is_forgiving(ctx):
    s = ctx.store
    sid = s.supplement(OMEGA3)["id"]
    for ident in (sid, OMEGA3, "오메가3", '{"id": %d, "name": "x"}' % sid, "알티지 오메가3"):
        assert s.supplement(ident)["id"] == sid, ident
    assert s.supplement("없는 제품") is None
