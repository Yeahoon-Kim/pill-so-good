"""New supplement (supplement_added): gate routing, review_supplement (engine amounts, totals, conflicts, slot),
add_supplement behind approval, revert, dose reminders after the add, the runner's policy. No LLM, no API key."""
import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agent import gate
from agent.run import run_once
from agent.state import StateStore
from agent.stub_model import RuleBasedChatModel
from agent.tools import Context, find_product, make_tools, open_kb, review_supp

ROOT = Path(__file__).resolve().parents[1]
LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
PERSONA = {"200700170351428": ("종합비타민", "07:00"), "200600200081475": ("오메가3", "07:30"),
           "200400200061000": ("칼슘+비타민 D", "19:00"), "20172880193513": ("철분", "12:30")}
CALMAG, HONGSAM, HONGSAM2 = "200400150831812", "2015000215265", "2015000215226"
LEVO, WARFARIN = "197400278", "200502107"


@pytest.fixture(scope="module")
def kb():
    conn = open_kb()
    yield conn
    conn.close()


def _rx(store, item_seq, name, atc, slots, start, event_id="setup"):
    store.add_prescription(event_id=event_id, item_seq=item_seq, name=name, atc=atc, ingredients=[], per_dose=1,
                           slots=slots, days=30, start=start, raw_text="", received_at=f"{start}T06:00")


@pytest.fixture
def ctx(kb):
    """The demo person after L1 was approved: levothyroxine 06:30, iron at lunch, calcium at dinner."""
    store = StateStore()
    store.set_profile(age=55, sex="F", life=LIFE, notify_level="include_info")
    names = dict(kb.execute("select report_no, name from products"))
    for no, (slot, _) in PERSONA.items():
        store.add_supplement(no, names[no], slot)
    store.set_schedule([{"kind": "supplement", "ref": no, "name": names[no], "time": t} for no, (_, t) in PERSONA.items()])
    _rx(store, LEVO, "씬지로이드정0.1밀리그램(레보티록신나트륨수화물)", "H03AA01", ["아침 식전"], "2026-12-01")
    store.mark("H03AA01", "schedule", "approved", "L1")
    c = Context(store, kb)
    c.start_event("M1", "2026-12-04T20:10", "supplement_added")
    return c


def tools(ctx):
    return {t.name: t for t in make_tools(ctx)}


def gate_run(store, id_, type_, at="2026-12-04T20:10", **kw):
    with store.acting(id_, "gate"):
        return gate.decide({"id": id_, "type": type_, "at": at, **kw}, store)


# --- gate -----------------------------------------------------------------------------------------------------------

def test_gate_routes_new_product_to_agent_and_skips_duplicates(ctx):
    s = ctx.store
    assert gate_run(s, "x1", "supplement_added").route == "skip"                   # nothing named
    assert gate_run(s, "x2", "supplement_added", text="뼈 건강엔 칼슘마그네슘").route == "agent"
    dup = gate_run(s, "x3", "supplement_added", text="GC녹십자웰빙 초임계 알티지 오메가3 한 통 더")
    assert dup.route == "skip" and dup.action == "skip" and "이미 목록에 있는 영양제" in dup.reason
    assert dup.detail["report_no"] == "200600200081475"
    assert gate_run(s, "x4", "supplement_added", report_no="20172880193513").route == "skip"
    assert gate_run(s, "x5", "supplement_added", text="오메가3").route == "agent"   # a word, not the product: agent reads it


# --- finding the product ----------------------------------------------------------------------------------------------

CALMAG_TEXT = "뼈 건강엔 칼슘마그네슘 (한미양행)"      # three products share the name: the box's maker settles it


def test_find_product_exact_brand_prefixed_ambiguous_and_missing(kb):
    same = find_product(kb, "뼈 건강엔 칼슘마그네슘")                         # 3 makers → the person picks
    assert same["match"] == "confirm" and CALMAG in [c["report_no"] for c in same["candidates"]]
    assert all(c["manufacturer"] for c in same["candidates"]) and len(same["candidates"]) <= 5
    assert find_product(kb, CALMAG_TEXT)["product"]["report_no"] == CALMAG
    assert find_product(kb, "정관장 홍삼정 에브리타임 마일드")["product"]["report_no"] == HONGSAM   # brand on the box
    amb = find_product(kb, "에브리타임")                     # a product is named just that, but 26 more contain it
    assert amb["match"] == "confirm" and amb["product"] is None
    assert {HONGSAM, HONGSAM2} <= {c["report_no"] for c in amb["candidates"]}
    assert find_product(kb, "", report_no=HONGSAM2)["product"]["name"] == "에브리타임로얄"
    assert find_product(kb, "없는제품이름xyz")["match"] == "none"
    # a brand that is not in the MFDS list: close candidates only, never one of them as "the" product
    other = find_product(kb, "담백하루 초임계 알티지 오메가3")
    assert other["match"] == "confirm" and other["product"] is None and "담백하루" in other["why"][0]
    assert not any("수출" in c["name"] for c in amb["candidates"])


# --- review_supplement --------------------------------------------------------------------------------------------------

def test_review_calmag_sums_overlaps_and_spaces_from_levothyroxine(ctx):
    before = len(ctx.store.supplements())
    out = review_supp(ctx, CALMAG_TEXT)
    assert out["status"] == "found" and out["product"]["report_no"] == CALMAG
    assert out["confirmed_item"]["how"] == "exact" and out["confirmed_item"]["manufacturer"] == "주식회사한미양행"
    amounts = {i["ingredient"]: (i["amount"], i["unit"]) for i in out["ingredients"]}
    assert amounts["calcium"] == (300.0, "mg") and amounts["magnesium"] == (150.0, "mg")
    tot = {t["ingredient"]: t for t in out["totals"]}
    assert tot["calcium"]["total"] == 900.0 and tot["calcium"]["overlap"] and tot["calcium"]["limit"]["status"] == "within"
    assert tot["vitamin_d"]["total"] == 30.0 and not tot["magnesium"]["overlap"]
    assert set(out["overlap"]) >= {"칼슘", "비타민 D", "아연", "망간"} and out["over_limit"] == []
    conf = out["conflicts"]
    assert conf["has_specific"] and not conf["consult_warning"]
    (g,) = conf["summary"]
    assert (g["drug"], g["ingredient"], g["resolution"], g["official_hours"]) == ("씬지로이드", "calcium", "spacing", False)
    assert "ODS_SCOOP2011" in g["sources"]
    d = out["draft"]
    assert [t["time"] for t in d["times"]] == ["19:00"]                      # not breakfast: 4 h from 06:30 levothyroxine
    assert any("ODS_SCOOP2011" in r for r in d["spacing_rules"]) and any("MEDLINEPLUS_IRON" in r for r in d["spacing_rules"])
    assert not d["violations"]
    assert len(ctx.store.supplements()) == before                            # a read tool: nothing recorded
    assert len(json.dumps(out, ensure_ascii=False)) < 12000                  # fits the trace (web evidence reads it)


def test_review_hongsam_with_warfarin_needs_consult_with_official_sources(ctx):
    _rx(ctx.store, WARFARIN, "쿠파린정5밀리그램(와파린나트륨)", "B01AA03", ["저녁 식후"], "2026-12-09", "W1")
    out = review_supp(ctx, "정관장 홍삼정 에브리타임 마일드")
    conf = out["conflicts"]
    assert conf["consult_warning"]
    (g,) = [g for g in conf["summary"] if g["drug"] == "쿠파린"]
    assert g["resolution"] == "consult" and g["level"] == "warn" and g["ingredient"] == "ginsenoside_rg1_rb1_rg3"
    assert {"MFDS_HID_DRUG", "MFDS_I2710", "MFDS_I0030"} <= set(g["sources"])
    assert not any(x["drug"] == "씬지로이드" for x in conf["summary"])         # no ginseng note for levothyroxine


def test_review_already_taking_and_ambiguous(ctx):
    assert review_supp(ctx, "", "20172880193513")["status"] == "already_taking"
    amb = review_supp(ctx, "에브리타임")
    assert amb["status"] == "needs_confirmation" and len(amb["candidates"]) == 5
    assert ctx.supp["status"] == "needs_confirmation" and ctx.item["status"] == "needs_confirmation"
    again = review_supp(ctx, "에브리타임", HONGSAM)          # the agent may not pick for the person
    assert again["status"] == "needs_confirmation"
    ctx.item["confirmed"] = HONGSAM                         # the person picked it (runner, confirm_item)
    found = review_supp(ctx, "", HONGSAM)
    assert found["status"] == "found" and found["confirmed_item"]["how"] == "user"


# --- add_supplement, reminders, revert ------------------------------------------------------------------------------------

def test_add_supplement_enters_list_and_reminders_then_revert_removes_it(ctx):
    s, t = ctx.store, tools(ctx)
    draft = json.loads(t["review_supplement"].invoke({"product_text": CALMAG_TEXT}))["draft"]
    hash_before = s.supp_hash()
    with s.acting("M1", "write"):
        res = json.loads(t["add_supplement"].invoke({"draft_id": draft["draft_id"], "summary": "칼슘마그네슘 19:00"}))
    assert res["status"] == "먹는 중" and res["times"] == ["19:00"]
    assert s.supplement(CALMAG)["active"] and s.supplement_times()[CALMAG] == ["19:00"]
    assert s.supp_hash() != hash_before and s.handled("H03AA01")             # levothyroxine checked with the new set
    due = gate_run(s, "D05", "dose_due", at="2026-12-05T19:00")
    assert {r["ref"] for r in due.detail["reminded"]} == {CALMAG, "200400200061000"}
    taken = gate_run(s, "T", "dose_taken", at="2026-12-05T19:05", items=["칼슘마그네슘"])
    assert [r["ref"] for r in taken.detail["recorded"]] == [CALMAG]
    # a later refill of the same levothyroxine is not re-asked (same drug × the new supplement set)
    refill = gate_run(s, "L2", "prescription_added", at="2026-12-29T10:30",
                      text="씬지로이드정0.1mg 1정 / 1일 1회 아침 식전(공복) / 30일분")
    assert refill.route == "skip"
    # undo the approved add: out of the list and the schedule
    back = gate_run(s, "R1", "revert", target="M1")
    assert back.detail["undo"]["changed"]
    assert any(c["what"] == "칼슘마그네슘" and c["after"] == "목록에 없음" for c in back.detail["undo"]["changes"])
    assert not any(x["report_no"] == CALMAG for x in s.supplements()) and CALMAG not in s.supplement_times()
    assert s.supp_hash() == hash_before
    again = gate_run(s, "M1b", "supplement_added", text="뼈 건강엔 칼슘마그네슘")
    assert again.route == "agent"                                             # after the revert it is new again


def test_paused_add_is_skipped_by_reminders_and_keeps_the_set(ctx):
    s, t = ctx.store, tools(ctx)
    _rx(s, WARFARIN, "쿠파린정5밀리그램(와파린나트륨)", "B01AA03", ["저녁 식후"], "2026-12-09", "W1")
    s.mark("B01AA03", "notify", "approved", "W1")
    ctx.start_event("HS1", "2026-12-12T15:00", "supplement_added")
    review = json.loads(t["review_supplement"].invoke({"product_text": "정관장 홍삼정 에브리타임 마일드"}))
    hash_before = s.supp_hash()
    with s.acting("HS1", "write"):
        t["add_supplement"].invoke({"draft_id": review["draft"]["draft_id"], "summary": "홍삼 07:30 (쉬는 상태)",
                                    "paused_reason": "쿠파린 복용 중: 상담 전까지 시작하지 않기"})
    h = s.supplement(HONGSAM)
    assert not h["active"] and "상담 전까지" in h["paused_reason"] and h["paused_event"] == "HS1"
    assert s.supp_hash() == hash_before                                       # paused: the active set is unchanged
    due = gate_run(s, "D13", "dose_due", at="2026-12-13T07:30")
    assert HONGSAM not in {r["ref"] for r in due.detail["reminded"]}
    assert HONGSAM in {r["ref"] for r in due.detail["skipped"]}
    w2 = gate_run(s, "W2", "prescription_added", at="2026-12-16T10:00",
                  text="쿠파린정5밀리그램(와파린나트륨) 1정 1일1회 저녁식후 30일분")
    assert w2.route == "skip"                                                 # warfarin refill: not asked again


# --- the runner's policy and the stub flow ----------------------------------------------------------------------------

PERSONA_FX = json.loads((ROOT / "fixtures" / "scenario_demo.json").read_text(encoding="utf-8"))["persona"]


def _fixture(events, setup=None):
    return {"persona": PERSONA_FX, "tracks": [{"id": "t", "profile": {}, "setup": setup or {}, "events": events}]}


WARF_SETUP = {"prescriptions": [{"item_seq": WARFARIN, "slots": ["저녁 식후"], "days": 30, "start": "2026-12-09"}]}


class StartsGinsengAnyway(RuleBasedChatModel):
    """Proposes adding the ginseng product as active despite the consult warning: the policy must refuse it."""

    def _next(self, messages):
        msg = super()._next(messages)
        for tc in msg.tool_calls:
            if tc["name"] == "add_supplement":
                tc["args"].pop("paused_reason", None)
        return AIMessage(content="", tool_calls=msg.tool_calls)


def test_policy_refuses_active_add_with_consult_warning(tmp_path):
    ev = [{"id": "H", "type": "supplement_added", "at": "2026-12-12T15:00", "text": "홍삼정에브리타임마일드",
           "expect": {"action": "propose"}},
          {"id": "H-ok", "type": "user_decision", "at": "2026-12-12T15:05", "decisions": {"*": "approve"},
           "expect": {"state_checks": [f"supplement_absent:{HONGSAM}"]}}]
    rows = run_once(_fixture(ev, WARF_SETUP), StartsGinsengAnyway(), tmp_path)
    h = next(r for r in rows if r["event"] == "H")
    assert h["policy_rejects"] == ["add_supplement"]
    assert next(r for r in rows if r["event"] == "H-ok")["pass"]             # nothing was added


def test_stub_flow_ambiguous_then_add_paused(tmp_path):
    ev = [{"id": "H", "type": "supplement_added", "at": "2026-12-12T15:00", "text": "에브리타임",
           "expect": {"action": "propose", "confirm_requested": True,
                      "tools_required": ["confirm_item", "add_supplement", "notify"]}},
          {"id": "H-pick", "type": "user_decision", "at": "2026-12-12T15:02", "decisions": {"confirm_item": "approve"},
           "choice": HONGSAM, "expect": {"outcome": {"confirm_item": "approve"}}},
          {"id": "H-ok", "type": "user_decision", "at": "2026-12-12T15:05", "decisions": {"*": "approve"},
           "expect": {"outcome": {"add_supplement": "approve"}}},
          {"id": "X", "type": "prescription_added", "at": "2026-12-13T09:00",
           "text": "타이레놀정500mg 1정 1일 3회 아침/점심/저녁 식후 3일분 (2026-12-13)", "expect": {"action": "silent"}}]
    rows = run_once(_fixture(ev, WARF_SETUP), RuleBasedChatModel(), tmp_path)
    assert all(r["pass"] for r in rows), [(r["event"], r["why"]) for r in rows]
    calls = [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    reviews = [c["args"] for c in calls if c["type"] == "tool_call" and c["name"] == "review_supplement"]
    assert reviews[0] == {"product_text": "에브리타임"} and reviews[1] == {"report_no": HONGSAM}
    store = StateStore(tmp_path / "state_t.db")
    added = [s for s in store.supplements() if s["report_no"] in (HONGSAM, HONGSAM2)]
    assert len(added) == 1 and added[0]["report_no"] == HONGSAM and not added[0]["active"]


def test_unknown_brand_gets_partial_candidates_and_suggestions():
    """'담백하루' is not in the MFDS list: offer products sharing the generic half ('하루') for the person to pick or
    say 목록에 없음; nonsense still ends as none; a suggestion pick ('name (maker)') resolves to one record."""
    import sqlite3
    from agent.match import find_product, suggest
    from agent.tools import open_kb
    kb = open_kb()
    r = find_product(kb, "담백하루")
    assert r["match"] == "confirm" and r["product"] is None and r["candidates"]
    assert all("하루" in c["name"] for c in r["candidates"])
    s = suggest(kb, "담백하루")
    assert s["kind"] == "partial" and s["items"]
    for item in suggest(kb, "뼈 건강엔")["items"][:5]:
        assert find_product(kb, item["value"])["match"] == "exact" or item["report_no"]
    assert find_product(kb, "하루안 (팜크로스)")["match"] == "exact"
    assert find_product(kb, "Zyntrax Velmora")["match"] == "none"
    assert suggest(kb, "Zyntrax Velmora")["items"] == []
    assert suggest(kb, "홍")["items"] == []                       # under two letters: no search


def test_products_endpoint_and_report_no_pick():
    from agent.web.server import product_suggestions
    r = product_suggestions("홍삼정 에브")
    assert r["kind"] == "contains" and any("에브리타임" in x["name"] for x in r["items"])
