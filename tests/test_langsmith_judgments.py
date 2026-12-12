"""LangSmith evaluators (eval/judgments.py): offline, no network, no LLM."""
import json
from pathlib import Path

import pytest

from eval.baselines import BASELINES, run_baseline
from eval.judgments import build_examples, judgment, row_output, totals
from eval.score import expected_items, score_rows

ROOT = Path(__file__).resolve().parents[1]


def _scores(res):
    return {r["key"]: r["score"] for r in res["results"]}


def test_judgment_cases():
    quiet = {"expect": "skip", "duplicate": False, "rejected_before": False, "no_notify": False}
    loud = {"expect": "propose", "duplicate": False, "rejected_before": False, "no_notify": False}
    assert _scores(judgment({"actual": "silent"}, loud)) == {"miss": 1, "false_alarm": 0, "duplicate": 0}
    assert _scores(judgment({"actual": "notify"}, quiet)) == {"miss": 0, "false_alarm": 1, "duplicate": 0}
    assert _scores(judgment({"actual": "notify"}, {**quiet, "duplicate": True})) == \
        {"miss": 0, "false_alarm": 1, "duplicate": 1}
    assert _scores(judgment({"actual": "skip"}, {**quiet, "duplicate": True})) == \
        {"miss": 0, "false_alarm": 0, "duplicate": 0}
    # approval-gated refill reminder counts as an alert even when the conclusion is silent
    assert _scores(judgment({"actual": "silent", "attempted": ["create_refill_reminder"]}, loud))["miss"] == 0
    assert _scores(judgment(row_output(None), loud))["miss"] == 1        # no row = nothing reached the user


@pytest.mark.parametrize("fixture,expected", [
    ("scenario_demo.json", {"B1 항상 알림": (0, 43, 5), "B2 엔진 그대로 전달": (0, 7, 5)}),
    ("scenario_recheck.json", {"B1 항상 알림": (0, 12, 3), "B2 엔진 그대로 전달": (0, 1, 0)}),
])
def test_totals_match_eval_score(fixture, expected):
    fx = json.loads((ROOT / "fixtures" / fixture).read_text(encoding="utf-8"))
    ex = build_examples(fx, fixture, "ds")
    assert len(ex) == len(expected_items(fx))
    assert len({e["id"] for e in ex}) == len(ex)
    for name, (m, f, d) in expected.items():
        rows = run_baseline(BASELINES[name], fx)
        by = {(r["track"], r["event"]): r for r in rows}
        outs = [row_output(by.get((e["inputs"]["track"], e["inputs"]["event_id"]))) for e in ex]
        tot = _scores(totals(outs, [e["outputs"] for e in ex]))
        ref = score_rows(expected_items(fx), rows)
        assert (tot["total_miss"], tot["total_false_alarm"], tot["total_duplicate"]) == \
            (ref["miss"], ref["false_alarm"], ref["duplicate"]) == (m, f, d)
        assert tot["gate_pass"] == int(m == 0 and d == 0) and tot["n_scored"] == len(ex)


def test_example_ids_stable():
    fx = json.loads((ROOT / "fixtures" / "scenario_demo.json").read_text(encoding="utf-8"))
    assert [e["id"] for e in build_examples(fx, "x", "ds")] == [e["id"] for e in build_examples(fx, "x", "ds")]
    assert len(build_examples(fx, "x", "ds")) == 63
