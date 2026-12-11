"""Score per-event outcomes against the fixture's expected actions (docs/design.md section 9).

alerted = propose | notify (something reaches the user)     quiet = silent | skip
Events scored: those whose fixture `expect.action` exists (user_decision events carry `outcome` instead, not scored).
  miss         expected alerted (propose/notify), got quiet
  false alarm  expected quiet (silent/skip), got alerted
  duplicate    got alerted on an event the fixture marks as a repeat of something already handled
               (`expect.duplicate_of: <event id>` or `expect.duplicate: true`: re-prescription S7, reminder for a
               slot already taken S3-due, stock alert with refill already registered S9>stock_low, re-asking a
               rejected proposal R-refill), or re-alerted about a drug whose earlier proposal the user rejected
               (same ATC, later event in the same track). Plain `skip`/`silent` records are NOT duplicates.
A duplicate is also a false alarm when the event is expected quiet (counted in both); gate: miss == 0 and duplicate == 0.
Follow-up events: an event's `followups.<type>` ({item_seq, atc, expect}) are gate-generated events scored as
`<parent>><type>` rows (id `<parent>><type>`): stock_low, and routine_check (re-check after a change of what / when
she takes, also after an approval: `<user_decision>>routine_check`). A follow-up the fixture does not list fails the
replay (expect "(예상 안 한 ...)"), so an unexpected re-check is never silently accepted. An approval-gated `create_refill_reminder` counts as an alert.
"""
from __future__ import annotations

import json
from pathlib import Path

ALERT = {"propose", "notify"}
ALERT_TOOLS = {"create_refill_reminder"}      # approval-gated tool: reaches the user like a propose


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
                # an approval that changes what she takes can fire a re-check (`<decision>>routine_check`)
                for k, v in (ev.get("followups") or {}).items():
                    ex = v.get("expect") or {}
                    if ex.get("action"):
                        out.append({"track": track["id"], "event": f"{ev['id']}>{k}", "type": k, "expect": ex["action"],
                                    "atc": None, "no_notify": "notify" in ex.get("tools_forbidden", []),
                                    "duplicate": bool(ex.get("duplicate_of") or ex.get("duplicate")),
                                    "duplicate_of": ex.get("duplicate_of"), "rejected_before": False})
                continue
            drug = resolve_drug(ev) if ev["type"] in ("prescription_added", "prescription_ended") else None
            atc = drug["atc"] if drug else None
            if ev["type"] == "prescription_added":
                last_drug = atc
            fups = [(f"{ev['id']}>{k}", k, v.get("atc"), v.get("expect") or {}) for k, v in (ev.get("followups") or {}).items()]
            for eid, typ, a, ex in [(ev["id"], ev["type"], atc, ev.get("expect") or {})] + fups:
                if ex.get("action"):
                    out.append({"track": track["id"], "event": eid, "type": typ, "expect": ex["action"],
                                "atc": a, "no_notify": "notify" in ex.get("tools_forbidden", []),
                                "duplicate": bool(ex.get("duplicate_of") or ex.get("duplicate")),
                                "duplicate_of": ex.get("duplicate_of"),
                                "rejected_before": a in rejected if a and typ != "stock_low" else False})
    return out


def is_alert(row: dict | None) -> bool:
    if not row:
        return False
    return row.get("actual") in ALERT or bool(ALERT_TOOLS & set(row.get("attempted") or []))


def score_rows(items: list[dict], rows: list[dict]) -> dict:
    by = {(r["track"], r["event"]): r for r in rows}
    per, miss, fa, dup, pref = [], 0, 0, 0, 0
    for it in items:
        r = by.get((it["track"], it["event"]))
        actual = r["actual"] if r else None
        alerted = is_alert(r)
        want = it["expect"] in ALERT
        is_miss = want and not alerted
        is_fa = (not want) and alerted
        is_dup = alerted and (it.get("duplicate", False) or it["rejected_before"])
        # preference violation (extra, not a gate metric): notify sent where the fixture forbids `notify` (P1 warning_only)
        used_notify = bool(r) and (actual == "notify" or "notify" in (r.get("attempted") or []))
        is_pref = it["no_notify"] and used_notify
        miss += is_miss; fa += is_fa; dup += is_dup; pref += is_pref
        per.append({"track": it["track"], "event": it["event"], "expect": it["expect"], "actual": actual,
                    "miss": is_miss, "false_alarm": is_fa, "duplicate": is_dup, "pref_violation": bool(is_pref)})
    return {"n": len(items), "miss": miss, "false_alarm": fa, "duplicate": dup,
            "pref_violation": pref, "gate_pass": miss == 0 and dup == 0, "per_event": per}


def load_run_rows(run_dir: str | Path) -> list[list[dict]]:
    """One row list per repeat. Formats: combined top-level summary.json whose rows carry `run` (grouped by it),
    plain single-run summary.json, or run1..N/summary.json."""
    d = Path(run_dir)
    if (d / "summary.json").exists():
        rows = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        if any("run" in r and r["run"] is not None for r in rows):
            groups: dict = {}
            for r in rows:
                groups.setdefault(r.get("run"), []).append(r)
            return [groups[k] for k in sorted(groups, key=lambda x: (x is None, x))]
        return [rows]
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
