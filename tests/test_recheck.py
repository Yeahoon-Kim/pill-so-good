"""Start check and re-check (docs/design.md 5-2, agent/recheck.py): only what is new is reported, once; spacing → a
schedule fix that moves as little as possible; over the limit / functional amount → information only (policy A)."""
import json
from pathlib import Path

import pytest

from agent import gate, recheck
from agent.run import Session, run_once
from agent.state import StateStore, Trace
from agent.stub_model import RuleBasedChatModel
from agent.tools import open_kb
from agent.web import views
from agent.web.server import _readonly_store, render
from eval.baselines import b2_engine_passthrough
from eval.score import expected_items

ROOT = Path(__file__).resolve().parents[1]
DEMO = json.loads((ROOT / "fixtures" / "scenario_demo.json").read_text(encoding="utf-8"))
RECHECK = json.loads((ROOT / "fixtures" / "scenario_recheck.json").read_text(encoding="utf-8"))
IRON, CALCIUM, NUTRI, KWANGDONG = "20172880193513", "200400200061000", "200400200072322", "200400200142096"


@pytest.fixture(scope="module")
def kb():
    return open_kb()


def _session(tmp_path, fixture=DEMO, track=0, level=None) -> Session:
    tr = dict(fixture["tracks"][track], events=[])
    if level:
        tr["profile"] = {"notify_level": level}
    return Session(tr, fixture["persona"], RuleBasedChatModel(), tmp_path, Trace(None))


def test_start_check_moves_only_iron(tmp_path, kb):
    s = _session(tmp_path)
    assert [f["key"] for f in recheck.findings(s.store, kb)] == [f"spacing|{IRON}|{CALCIUM}|MEDLINEPLUS_IRON"]
    v = gate.decide({"id": "R0", "type": "routine_check", "at": "2026-12-01T08:00", "reason": "start"}, s.store, kb)
    assert v.route == "agent" and v.detail["reason"] == "start"
    d = v.detail["draft"]
    assert [(c["report_no"], c["from"], c["to"]) for c in d["changes"]] == [(IRON, ["07:30"], ["19:30"])]
    assert "MEDLINEPLUS_IRON" in d["notes"][0]
    plan = s.store.draft(d["draft_id"])
    assert plan["card_notes"] and {e["ref"] for e in plan["entries"]} == {e["ref"] for e in s.store.schedule()}
    # reported once: a second start check has nothing left
    again = gate.decide({"id": "R0b", "type": "routine_check", "reason": "start"}, s.store, kb)
    assert again.route == "skip" and "새로 알릴" in again.reason


def test_new_means_after_minus_before_reported_and_baseline(tmp_path, kb):
    s = _session(tmp_path)          # persona A: iron–calcium clash from the start (baseline)
    after = recheck.findings(s.store, kb)
    assert recheck.new_after_change([], after, s.store) == []            # there from the start: the start check's
    assert recheck.unreported(after, s.store) == after                    # …which still reports it
    recheck.mark(s.store, after, "routed", "R0")
    assert recheck.unreported(after, s.store) == []


def test_over_limit_info_include_vs_warning_only(tmp_path, kb):
    for level, route in (("include_info", "agent"), ("warning_only", "skip")):
        (tmp_path / level).mkdir()
        s = _session(tmp_path / level, RECHECK, 0, level)             # persona R, second iron paused
        before = recheck.findings(s.store, kb)
        sup = s.store.supplement(NUTRI)
        s.store.set_supplement_active(sup["id"], True)
        new = recheck.new_after_change(before, recheck.findings(s.store, kb), s.store)
        assert [f["key"] for f in new] == ["over|iron"] and new[0]["over_effect"]["source"] == "EFSA_FE2024"
        v = gate.decide({"id": "X>routine_check", "type": "routine_check", "cause": "X",
                         "new": [f["key"] for f in new]}, s.store, kb)
        assert v.route == route and "draft" not in v.detail
        if route == "skip":
            assert "경고만" in v.reason and "EFSA_FE2024" in v.reason
        assert recheck.new_after_change([], recheck.findings(s.store, kb), s.store) == []   # never twice


def test_policy_for_routine_check(tmp_path):
    s = _session(tmp_path)
    s.ctx.detail = {}
    row = {"type": "routine_check", "kind": "routine_check"}
    assert "시간표" in s._policy(row, {"name": "update_schedule", "args": {}})
    assert "안내" in s._policy(row, {"name": "notify", "args": {"level": "warning"}})
    assert s._policy(row, {"name": "notify", "args": {"level": "info"}}) is None
    assert s._policy(row, {"name": "pause_supplement", "args": {}})


def test_recheck_fixture_replays_with_stub(tmp_path):
    rows = run_once(RECHECK, RuleBasedChatModel(), tmp_path)
    failed = [(r["event"], r["why"]) for r in rows if not r["pass"]]
    assert not failed, failed
    fired = sorted(r["event"] for r in rows if r["type"] == "routine_check")
    assert fired == ["RC3>routine_check", "RC6>routine_check", "RW1>routine_check"]   # nothing else, no repeats
    by = {r["event"]: r for r in rows}
    assert by["RW1>routine_check"]["gate"] == "skip" and by["RW1>routine_check"]["tokens"]["input"] == 0
    assert "재점검" in by["RC2"]["gate_reason"] and "RC3>routine_check" in by["RC4"]["gate_reason"]


def test_eval_scores_decision_followups_and_b2():
    fx = {"persona": DEMO["persona"], "tracks": [{"id": "t", "events": [
        {"id": "A-ok", "type": "user_decision", "decisions": {"*": "approve"},
         "followups": {"routine_check": {"expect": {"action": "propose"}}}}]}]}
    assert [(i["event"], i["expect"]) for i in expected_items(fx)] == [("A-ok>routine_check", "propose")]
    assert b2_engine_passthrough({"type": "routine_check"}, DEMO["persona"])["action"] == "notify"
    ids = {i["event"] for i in expected_items(RECHECK)}
    assert {"RC3>routine_check", "RC6>routine_check", "RW1>routine_check"} <= ids


def test_demo_start_check_and_overdose_cards(tmp_path):
    rows = run_once(DEMO, RuleBasedChatModel(), tmp_path)
    by = {r["event"]: r for r in rows}
    assert by["R0"]["actual"] == "propose" and by["FE1"]["actual"] == "propose"
    assert not [r for r in rows if r["event"].endswith(">routine_check")]       # rechecks in the demo stay quiet
    trace = [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    store = _readonly_store(tmp_path / "state_demo.db")
    data = render(trace, {"demo": store}, views.read_trace(tmp_path / "web_states.jsonl"))
    steps = {s["id"]: s for s in data["steps"]}
    r0 = steps["R0"]
    assert r0["type_label"] == "시작 점검"
    assert any("MEDLINEPLUS_IRON" in {x["id"] for x in e["sources"]} for e in r0["evidence"])
    acts = [a for it in r0["interrupts"] for a in it["actions"]]
    card = views.describe_action(next(a for a in acts if a["name"] == "update_schedule"), store)
    assert card["changes"] == [{"name": "철분", "from": ["07:30"], "to": ["19:30"]}] and card["notes"]
    fe = [a for it in steps["FE1"]["interrupts"] for a in it["actions"]]
    assert [a["name"] for a in fe] == ["add_supplement"]                         # warning_only: no notify
    card = views.describe_action(fe[0], store)
    assert any("EFSA_FE2024" in n and "104.4%" in n for n in card["notes"])
    assert "다시 점검" in steps["FE1-ok"]["reason"] or "재점검" in steps["FE1-ok"]["reason"]
