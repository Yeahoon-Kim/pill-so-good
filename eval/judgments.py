"""Scored judgments as LangSmith-style examples + code evaluators (no network, no LLM; scripts/langsmith_eval.py uploads).

One example = one scored row of `eval.score.expected_items` (same 63 demo / 15 recheck rows as `eval.compare`).
  inputs            fixture, track, event id, type, position in the track, the event payload from the fixture
                    (for a gate follow-up `<parent>><kind>` the parent's `followups[kind]`), with `expect` removed
  reference outputs the item fields `eval.score.score_rows` reads (expect, duplicate, duplicate_of, rejected_before,
                    no_notify, atc). `rejected_before` is derived from fixture order by expected_items, not a new label.
The evaluators call `eval.score.score_rows` on one (item, row) pair, so per-example 0/1 values sum to exactly the
totals eval.compare reports. Nothing here re-implements the scoring rules.
"""
from __future__ import annotations

import uuid

from eval.score import expected_items, score_rows

NAMESPACE = uuid.UUID("6f1c2a4e-9b7d-4c1e-8a35-2d0f5e7b9c11")
ITEM_KEYS = ("expect", "duplicate", "duplicate_of", "rejected_before", "no_notify", "atc", "type")
METRICS = ("miss", "false_alarm", "duplicate")


def _payloads(fixture: dict) -> dict:
    """(track, event id) -> (position, payload without expect) for every event and gate follow-up."""
    out = {}
    for track in fixture["tracks"]:
        for pos, ev in enumerate(track["events"], 1):
            out[(track["id"], ev["id"])] = (pos, {k: v for k, v in ev.items() if k not in ("expect", "followups")})
            for kind, fu in (ev.get("followups") or {}).items():
                out[(track["id"], f"{ev['id']}>{kind}")] = (pos, {k: v for k, v in fu.items() if k != "expect"})
    return out


def build_examples(fixture: dict, fixture_name: str, dataset: str) -> list[dict]:
    payloads = _payloads(fixture)
    out = []
    for it in expected_items(fixture):
        pos, payload = payloads[(it["track"], it["event"])]
        out.append({
            "id": str(uuid.uuid5(NAMESPACE, f"{dataset}/{it['track']}/{it['event']}")),
            "inputs": {"fixture": fixture_name, "track": it["track"], "event_id": it["event"], "type": it["type"],
                       "position": pos, "event": payload},
            "outputs": {k: it.get(k) for k in ITEM_KEYS},
            "metadata": {"track": it["track"], "type": it["type"]},
        })
    return out


def row_output(row: dict | None) -> dict:
    """What a system did on one event, in the shape the scorer reads (row None = no row for this event)."""
    if not row:
        return {"actual": None, "attempted": [], "reason": "no row for this event"}
    reason = row.get("reason") or (row.get("conclusion") or {}).get("reason") or row.get("gate_reason") or ""
    return {"actual": row.get("actual"), "attempted": list(row.get("attempted") or []), "reason": str(reason)[:300]}


def _per_event(outputs: dict, ref: dict) -> dict:
    item = {"track": "t", "event": "e", **ref}
    row = {"track": "t", "event": "e", **(outputs or {})}
    return score_rows([item], [row])["per_event"][0]


def judgment(outputs: dict, reference_outputs: dict) -> dict:
    """Per-example evaluator: miss / false_alarm / duplicate as 0/1 (lower is better)."""
    pe = _per_event(outputs, reference_outputs)
    return {"results": [{"key": k, "score": int(pe[k])} for k in METRICS]}


def totals(outputs: list[dict], reference_outputs: list[dict]) -> dict:
    """Summary evaluator: counts over the dataset plus the gate (miss == 0 and duplicate == 0)."""
    sums = {k: 0 for k in METRICS}
    for o, r in zip(outputs, reference_outputs):
        pe = _per_event(o, r)
        for k in METRICS:
            sums[k] += int(pe[k])
    res = [{"key": f"total_{k}", "score": v} for k, v in sums.items()]
    res.append({"key": "gate_pass", "score": int(sums["miss"] == 0 and sums["duplicate"] == 0)})
    res.append({"key": "n_scored", "score": len(outputs)})
    return {"results": res}
