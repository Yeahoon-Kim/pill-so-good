"""Score per-event outcomes against the fixture's expected actions (docs/design.md section 9).

alerted = propose | notify (something reaches the user)     quiet = silent | skip
Events scored: those whose fixture `expect.action` exists (user_decision events carry `outcome` instead, not scored).
  miss         expected alerted (propose/notify), got quiet
  false alarm  expected quiet (silent/skip), got alerted
  duplicate    got alerted on an event expected `skip` (re-prescription already handled), or re-alerted about a
               drug whose earlier proposal the user rejected (same ATC, later event in the same track)
A duplicate is also a false alarm (counted in both); the gate requires miss == 0 and duplicate == 0.
"""
from __future__ import annotations

import json
from pathlib import Path

ALERT = {"propose", "notify"}


def expected_items(fixture: dict) -> list[dict]:
    """Ordered scored events with expectation and the set of drugs whose proposal was rejected before it."""
    from eval.baselines import resolve_drug
    out = []
    for track in fixture["tracks"]:
        last_drug, rejected = None, set()
        for ev in track["events"]:
            if ev["type"] == "user_decision":
                if any(v == "reject" for v in ev.get("decisions", {}).values()) and last_drug:
                    rejected.add(last_drug)
                continue
            drug = resolve_drug(ev) if ev["type"] in ("prescription_added", "prescription_ended") else None
            atc = drug["atc"] if drug else None
            if ev["type"] == "prescription_added":
                last_drug = atc
            exp = (ev.get("expect") or {}).get("action")
            if exp:
                out.append({"track": track["id"], "event": ev["id"], "type": ev["type"], "expect": exp,
                            "atc": atc, "no_notify": "notify" in (ev.get("expect") or {}).get("tools_forbidden", []),
                            "rejected_before": atc in rejected if atc else False})
    return out


def score_rows(items: list[dict], rows: list[dict]) -> dict:
    by = {(r["track"], r["event"]): r for r in rows}
    per, miss, fa, dup, pref = [], 0, 0, 0, 0
    for it in items:
        r = by.get((it["track"], it["event"]))
        actual = r["actual"] if r else None
        alerted = actual in ALERT
        want = it["expect"] in ALERT
        is_miss = want and not alerted
        is_fa = (not want) and alerted
        is_dup = alerted and (it["expect"] == "skip" or it["rejected_before"])
        # preference violation (extra, not a gate metric): notify sent where the fixture forbids `notify` (P1 warning_only)
        used_notify = bool(r) and (actual == "notify" or "notify" in (r.get("attempted") or []))
        is_pref = it["no_notify"] and used_notify
        miss += is_miss; fa += is_fa; dup += is_dup; pref += is_pref
        per.append({"track": it["track"], "event": it["event"], "expect": it["expect"], "actual": actual,
                    "miss": is_miss, "false_alarm": is_fa, "duplicate": is_dup, "pref_violation": bool(is_pref)})
    return {"n": len(items), "miss": miss, "false_alarm": fa, "duplicate": dup,
            "pref_violation": pref, "gate_pass": miss == 0 and dup == 0, "per_event": per}


def load_run_rows(run_dir: str | Path) -> list[list[dict]]:
    """summary.json of a run dir; an aggregate dir (run1..N) gives one row list per repeat."""
    d = Path(run_dir)
    if (d / "summary.json").exists():
        return [json.loads((d / "summary.json").read_text(encoding="utf-8"))]
    subs = sorted(p for p in d.glob("run*") if (p / "summary.json").exists())
    if not subs:
        raise FileNotFoundError(f"no summary.json in {d}")
    return [json.loads((p / "summary.json").read_text(encoding="utf-8")) for p in subs]


def aggregate(results: list[dict]) -> dict:
    """mean / min / max across repeats for each metric (for counts, max is the worst case)."""
    agg = {"repeats": len(results)}
    for k in ("miss", "false_alarm", "duplicate", "pref_violation"):
        v = [r[k] for r in results]
        agg[k] = {"mean": sum(v) / len(v), "min": min(v), "max": max(v)}
    agg["gate_pass_all"] = all(r["gate_pass"] for r in results)
    agg["n"] = results[0]["n"]
    return agg
