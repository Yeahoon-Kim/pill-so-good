"""Bundled read tools (one model call instead of 3~4): review_prescription, review_event. No LLM, no API key."""
import json

import pytest

from agent.state import StateStore
from agent.tools import Context, make_tools, open_kb, pick_drug

LIFE = {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"}
PERSONA = {"200700170351428": "종합비타민", "200600200081475": "오메가3", "200400200061000": "칼슘+비타민 D",
           "20172880193513": "철분"}
LEVO_SEQ, WARFARIN_SEQ = "197400278", "200502107"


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
    c.start_event("E1", "2026-12-10T09:10", "prescription_added")
    return c


def review(ctx, **args):
    tools = {t.name: t for t in make_tools(ctx)}
    return json.loads(tools["review_prescription"].invoke(args))


def test_pick_drug_clear_and_ambiguous(kb):
    assert pick_drug(kb, "씬지로이드정0.1mg")[0]["item_seq"] == LEVO_SEQ
    assert pick_drug(kb, "쿠파린정5밀리그램(와파린나트륨)")[0]["item_seq"] == WARFARIN_SEQ
    assert pick_drug(kb, "타이레놀정500mg")[0]["atc"] == "N02BE01"
    drug, hits = pick_drug(kb, "씬지로이드")
    assert drug is None and len(hits) > 1


def test_clear_match_records_and_drafts_for_spacing(ctx):
    r = review(ctx, drug_text="씬지로이드정0.1mg", slots=["아침 식전"], days=30, start="2026-12-10")
    assert r["status"] == "recorded" and r["drug"]["item_seq"] == LEVO_SEQ
    assert [rx["item_seq"] for rx in ctx.store.prescriptions()] == [LEVO_SEQ]
    assert r["recorded"]["times"] == ["06:30"] and r["already_handled"] == []
    assert r["conflicts"]["has_specific"] and ctx.has_specific_conflict()       # ctx.checked feeds the policy guard
    # Warnings are all solved by spacing. Since the #237 label data, the multivitamin's biotin/iodine also give
    # level-note consult items (thyroid test interference): advisory only, never a warning.
    groups = r["conflicts"]["summary"]
    assert {g["resolution"] for g in groups if g.get("level") not in ("note", "info")} == {"spacing"}
    assert all(g.get("level") in ("note", "info") for g in groups if g["resolution"] != "spacing")
    d = r["draft"]
    assert d and d["changes"] and ctx.store.draft(d["draft_id"])               # update_schedule can apply it
    s = r["state"]
    assert s["notify_level"] == "include_info" and len(s["supplements"]) == 4 and s["rejected"] == []
    assert all(isinstance(x["id"], int) for x in s["supplements"])


def test_ambiguous_returns_candidates_and_records_nothing(ctx):
    r = review(ctx, drug_text="씬지로이드", slots=["아침 식전"], days=30, start="2026-12-10")
    assert r["status"] == "needs_confirmation" and len(r["candidates"]) > 1
    assert LEVO_SEQ in [c["item_seq"] for c in r["candidates"]] and all(c["company"] for c in r["candidates"])
    assert ctx.store.prescriptions() == [] and not ctx.checked
    # the agent may not pick a candidate itself: only the person's pick (confirm_item) settles it
    r2 = review(ctx, drug_text="씬지로이드", slots=["아침 식전"], days=30, start="2026-12-10", item_seq=LEVO_SEQ)
    assert r2["status"] == "needs_confirmation" and ctx.store.prescriptions() == []
    ctx.item["confirmed"] = LEVO_SEQ
    r3 = review(ctx, drug_text="씬지로이드", slots=["아침 식전"], days=30, start="2026-12-10", item_seq=LEVO_SEQ)
    assert r3["status"] == "recorded" and r3["drug"]["item_seq"] == LEVO_SEQ and r3["confirmed_item"]["how"] == "user"


def test_not_found_records_nothing(ctx):
    r = review(ctx, drug_text="없는약이름정", slots=["아침 식후"], days=3)
    assert r["status"] == "not_found" and ctx.store.prescriptions() == []


def test_no_conflict_has_specific_false_and_no_draft(ctx):
    r = review(ctx, drug_text="타이레놀정500mg", slots=["아침 식후", "점심 식후", "저녁 식후"], days=3, start="2026-12-15")
    assert r["status"] == "recorded" and r["conflicts"]["has_specific"] is False
    assert r["conflicts"]["summary"] == [] and r["draft"] is None
    assert not ctx.has_specific_conflict()


def test_consult_conflict_without_spacing_has_no_draft(ctx):
    r = review(ctx, drug_text="쿠파린정5밀리그램(와파린나트륨)", slots=["저녁 식후"], days=30, start="2026-12-12")
    g = {x["ingredient"]: x for x in r["conflicts"]["summary"]}
    assert g["epa_dha"]["resolution"] == "consult" and g["epa_dha"]["supplement_ids"]
    assert r["draft"] is None


def test_review_event_stock_low_and_ended(ctx):
    tools = {t.name: t for t in make_tools(ctx)}
    tools["review_prescription"].invoke({"drug_text": "씬지로이드정0.1mg", "slots": ["아침 식전"], "days": 30,
                                         "start": "2026-12-10"})
    ctx.start_event("E2", "2027-01-03T08:00", "stock_low", {"item_seq": LEVO_SEQ})
    ev = json.loads(tools["review_event"].invoke({}))
    single = json.loads(tools["stock_status"].invoke({}))
    assert ev["stock"] == single and ev["state"]["notify_level"] == "include_info"
    rx = ctx.store.prescriptions()[0]
    ctx.start_event("E3", "2027-01-09T08:00", "prescription_ended",
                    {"prescription_id": rx["id"], "schedule_before": 0, "name": rx["name"], "atc": rx["atc"],
                     "event_id": "E1", "paused": []})
    ev = json.loads(tools["review_event"].invoke({}))
    assert ev["restore"]["draft_id"] and "paused_by_this_prescription" in ev["restore"] and "state" in ev
