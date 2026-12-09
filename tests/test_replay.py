"""Full replay of fixtures/scenario_step1.json through the real Deep Agent graph with the offline rule model:
interrupt → simulated approve/reject → state, trace and scoring. No API key needed."""
import json
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

from agent.run import run_once
from agent.stub_model import RuleBasedChatModel, parse_prescription

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "scenario_step1.json").read_text(encoding="utf-8"))


def test_parse_prescription():
    rx = parse_prescription("씬지로이드정0.1mg 1정 / 1일 1회 아침 식전(공복) / 30일분 조제일자 2026-12-10")
    assert rx == {"drug": "씬지로이드정0.1mg", "slots": ["아침 식전"], "days": 30, "start": "2026-12-10"}


def test_replay_all_scenarios_pass(tmp_path):
    rows = run_once(FIXTURE, RuleBasedChatModel(), tmp_path)
    assert [r["event"] for r in rows] == ["S1", "S2", "S4", "S5", "S6", "S7", "P1", "P1-ok"]
    failed = [(r["event"], r["why"]) for r in rows if not r["pass"]]
    assert not failed, failed
    trace = [json.loads(l) for l in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    types = {t["type"] for t in trace}
    assert {"event", "gate", "tool_call", "tool_result", "interrupt", "decision", "final"} <= types
    s7 = [t for t in trace if t["type"] == "gate" and t["event_id"] == "S7"][0]
    assert s7["route"] == "skip" and s7["reason"]
    assert not [t for t in trace if t.get("event_id") == "S7" and t["type"] == "tool_call"]   # no LLM call


def test_every_final_has_action_and_reason(tmp_path):
    rows = run_once(FIXTURE, RuleBasedChatModel(), tmp_path)
    for r in rows:
        if r["type"] == "prescription_added":
            assert r["conclusion"]["reason"], r["event"]


class NoisyModel(RuleBasedChatModel):
    """Tries to notify even when there is nothing drug-specific: the runner's policy must refuse it."""

    def _next(self, messages):
        msg = super()._next(messages)
        tried = any(isinstance(m, ToolMessage) and m.name == "notify" for m in messages)
        if (msg.tool_calls and msg.tool_calls[0]["name"] == "conclude" and msg.tool_calls[0]["args"]["action"] == "silent"
                and not tried):
            return AIMessage(content="", tool_calls=[self._call("notify", message="참고로 알려 드려요", level="info")])
        return msg


def test_policy_blocks_action_without_specific_conflict(tmp_path):
    fixture = {**FIXTURE, "tracks": [{"id": "main", "profile": {}, "events": [
        e for e in FIXTURE["tracks"][0]["events"] if e["id"] == "S6"]}]}
    rows = run_once(fixture, NoisyModel(), tmp_path)
    s6 = rows[0]
    assert s6["attempted"] == ["notify"] and s6["policy_rejects"] == ["notify"]
    assert not s6["pass"]                                    # the attempt still counts against the agent
    db_rows = [r for r in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines() if '"decision"' in r]
    assert any('"by": "policy"' in r for r in db_rows)
