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
    assert [e["event"] for e in s["per_event"] if e["duplicate"]] == ["S7"]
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
              "rejected_before": rb, "duplicate": d}
             for e, x, a, rb, d in [("a", "propose", "A", False, False), ("b", "silent", "B", False, False),
                                    ("c", "skip", "C", False, True), ("d", "notify", "D", False, False),
                                    ("e", "propose", "W", True, False), ("f", "skip", "F", False, False)]]
    rows = [{"track": "t", "event": "a", "actual": "silent"},      # miss
            {"track": "t", "event": "b", "actual": "notify"},      # false alarm
            {"track": "t", "event": "c", "actual": "propose"},     # duplicate (+ false alarm)
            {"track": "t", "event": "d", "actual": "notify"},      # ok
            {"track": "t", "event": "e", "actual": "propose"},     # alert expected, but re-alert of rejected -> duplicate
            {"track": "t", "event": "f", "actual": "notify"}]      # plain skip record alerted: false alarm, NOT duplicate
    s = score_rows(items, rows)
    assert (s["miss"], s["false_alarm"], s["duplicate"]) == (1, 3, 2)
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


FIX2 = json.loads((ROOT / "fixtures" / "scenario_step2.json").read_text(encoding="utf-8"))


def _score2(fn):
    return score_rows(expected_items(FIX2), run_baseline(fn, FIX2))


def test_step2_followups_are_scored_with_rows():
    ids = [i["event"] for i in expected_items(FIX2)]
    assert "S8>stock_low" in ids and "S9>stock_low" in ids and len(ids) == 22
    rows = {r["event"]: r for r in run_baseline(b1_always_notify, FIX2)}
    assert rows["S8>stock_low"]["type"] == "stock_low"


def test_step2_duplicates_only_marked_events():
    dups = {i["event"] for i in expected_items(FIX2) if i["duplicate"]}
    assert dups == {"S3-due", "S9>stock_low", "R-refill"}
    for fn, want in ((b1_always_notify, 3), (b2_engine_passthrough, 3)):
        s = _score2(fn)
        assert s["duplicate"] == want and s["miss"] == 0
        assert {e["event"] for e in s["per_event"] if e["duplicate"]} == dups
    assert _score2(b1_always_notify)["false_alarm"] == 12       # every quiet event, incl. plain gate records


def test_step2_b2_stock_low_notifies():
    rows = {r["event"]: r for r in run_baseline(b2_engine_passthrough, FIX2)}
    assert rows["S8>stock_low"]["actual"] == rows["S9>stock_low"]["actual"] == "notify"


def test_refill_reminder_tool_counts_as_alert():
    items = [{"track": "t", "event": "x", "type": "stock_low", "expect": "notify", "atc": None, "no_notify": False,
              "rejected_before": False, "duplicate": False}]
    s = score_rows(items, [{"track": "t", "event": "x", "actual": "skip", "attempted": ["create_refill_reminder"]}])
    assert s["miss"] == 0


def _rows(runs, **kw):
    return [{"track": "t", "event": "x", "actual": "skip", "run": r, **kw} for r in runs]


def test_load_run_rows_combined_and_dirs(tmp_path):
    (tmp_path / "comb").mkdir()
    (tmp_path / "comb" / "summary.json").write_text(json.dumps(_rows([1, 2, 3])), encoding="utf-8")
    assert len(load_run_rows(tmp_path / "comb")) == 3
    for n in (1, 2):
        d = tmp_path / "dirs" / f"run{n}"
        d.mkdir(parents=True)
        (d / "summary.json").write_text(json.dumps(_rows([None])), encoding="utf-8")
    assert len(load_run_rows(tmp_path / "dirs")) == 2
    (tmp_path / "one").mkdir()
    (tmp_path / "one" / "summary.json").write_text(json.dumps([{"track": "t", "event": "x", "actual": "skip"}]), encoding="utf-8")
    assert len(load_run_rows(tmp_path / "one")) == 1


def test_committed_step2_runs_score_clean():
    items = expected_items(FIX2)
    for d, n in (("runs/step2_haiku_x3", 3), ("runs/20261210_015426", 1)):
        p = ROOT / d
        if not p.exists():
            continue
        reps = load_run_rows(p)
        assert len(reps) == n
        for rows in reps:
            s = score_rows(items, rows)
            assert s["miss"] == 0 and s["duplicate"] == 0 and s["false_alarm"] == 0


def test_baseline_registry():
    assert len(BASELINES) == 2


def test_b2_supplement_added_forwards_the_product_and_duplicates():
    fx = json.loads((ROOT / "fixtures" / "scenario_demo.json").read_text(encoding="utf-8"))
    p = fx["persona"]
    assert b2_engine_passthrough({"type": "supplement_added", "id": "x", "text": "뼈 건강엔 칼슘마그네슘 (한미양행)"}, p)["action"] == "notify"
    assert b2_engine_passthrough({"type": "supplement_added", "id": "x", "text": "없는제품xyz"}, p)["action"] == "silent"
    rows = {r["event"]: r for r in run_baseline(b2_engine_passthrough, fx)}
    assert rows["M1"]["actual"] == rows["HS1"]["actual"] == rows["M2"]["actual"] == "notify"   # M2: no memory
    dups = {i["event"] for i in expected_items(fx) if i["duplicate"]}
    assert "M2" in dups
