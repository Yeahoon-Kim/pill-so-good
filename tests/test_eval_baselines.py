"""Offline tests for eval/ (no API key, no LLM)."""
import json
from pathlib import Path

from eval.baselines import BASELINES, b1_always_notify, b2_engine_passthrough, run_baseline
from eval.score import aggregate, expected_items, load_run_rows, score_rows

ROOT = Path(__file__).resolve().parents[1]
FIX = json.loads((ROOT / "fixtures" / "scenario_step1.json").read_text(encoding="utf-8"))


def _score(fn):
    return score_rows(expected_items(FIX), run_baseline(fn, FIX))


def test_expected_items_cover_scored_events():
    ids = [(i["track"], i["event"]) for i in expected_items(FIX)]
    assert ids == [("main", "S1"), ("main", "S4"), ("main", "S6"), ("main", "S7"), ("P1", "P1")]


def test_b1_notifies_everything():
    s = _score(b1_always_notify)
    assert s["miss"] == 0 and s["false_alarm"] == 2 and s["duplicate"] == 1 and not s["gate_pass"]
    assert s["pref_violation"] == 3      # S6, S7, P1 forbid notify


def test_b2_forwards_engine_items_incl_general_notes():
    rows = {r["event"]: r for r in run_baseline(b2_engine_passthrough, FIX)}
    assert rows["S1"]["actual"] == rows["S4"]["actual"] == "notify"
    assert rows["S6"]["actual"] == "notify"       # tylenol: only general/stomach/alcohol notes, still forwarded
    assert rows["S7"]["actual"] == "notify"       # no dedupe
    assert rows["S2"]["actual"] == "silent"       # user_decision: nothing to forward
    s = _score(b2_engine_passthrough)
    assert s["miss"] == 0 and s["false_alarm"] == 2 and s["duplicate"] == 1


def test_b2_event_type_choices():
    p = FIX["persona"]
    assert b2_engine_passthrough({"type": "dose_due", "id": "x"}, p)["action"] == "notify"
    assert b2_engine_passthrough({"type": "dose_taken", "id": "x"}, p)["action"] == "silent"
    assert b2_engine_passthrough({"type": "weird", "id": "x"}, p)["action"] == "silent"
    assert b1_always_notify({"type": "weird", "id": "x"}, p)["action"] == "notify"


def test_score_logic_synthetic():
    items = [{"track": "t", "event": e, "type": "prescription_added", "expect": x, "atc": a, "no_notify": False,
              "rejected_before": rb}
             for e, x, a, rb in [("a", "propose", "A", False), ("b", "silent", "B", False), ("c", "skip", "C", False),
                                 ("d", "notify", "D", False), ("e", "propose", "W", True)]]
    rows = [{"track": "t", "event": "a", "actual": "silent"},      # miss
            {"track": "t", "event": "b", "actual": "notify"},      # false alarm
            {"track": "t", "event": "c", "actual": "propose"},     # duplicate (+ false alarm)
            {"track": "t", "event": "d", "actual": "notify"},      # ok
            {"track": "t", "event": "e", "actual": "propose"}]     # alert expected, but re-alert of rejected -> duplicate
    s = score_rows(items, rows)
    assert (s["miss"], s["false_alarm"], s["duplicate"]) == (1, 2, 2)
    assert not s["gate_pass"]
    missing = score_rows(items[:1], [])                              # no output for an event counts as a miss
    assert missing["miss"] == 1


def test_rejected_proposal_flagged():
    fx = {"tracks": [{"id": "t", "events": [
        {"id": "e1", "type": "prescription_added", "text": "쿠파린정5밀리그램 1정", "expect": {"action": "propose"}},
        {"id": "d1", "type": "user_decision", "decisions": {"*": "reject"}, "expect": {}},
        {"id": "e2", "type": "prescription_added", "text": "쿠파린정5밀리그램 1정", "expect": {"action": "propose"}}]}]}
    items = expected_items(fx)
    assert [i["rejected_before"] for i in items] == [False, True]


def test_aggregate_mean_min():
    a = aggregate([{"miss": 0, "false_alarm": 1, "duplicate": 0, "pref_violation": 0, "gate_pass": True, "n": 5},
                   {"miss": 2, "false_alarm": 0, "duplicate": 0, "pref_violation": 0, "gate_pass": False, "n": 5}])
    assert a["miss"] == {"mean": 1.0, "min": 0, "max": 2} and not a["gate_pass_all"]


def test_committed_agent_runs_score_clean():
    items = expected_items(FIX)
    for d in ("runs/live_haiku_x3", "runs/20261210_013452"):
        p = ROOT / d
        if not p.exists():
            continue
        for rows in load_run_rows(p):
            s = score_rows(items, rows)
            assert s["miss"] == 0 and s["duplicate"] == 0


def test_baseline_registry():
    assert len(BASELINES) == 2
