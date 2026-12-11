"""Deterministic baselines over a replay fixture (docs/design.md section 9). No LLM, no network.

B1 "always notify":        every event -> notify.
B2 "engine pass-through":  forward the engine result as is. No dedupe, no memory of rejections, no preference
                           handling, no "is this drug-specific?" filter.

B2 per event type (choices for step 2 events, documented here and in the report):
  prescription_added / prescription_ended : resolve the drug (event["item_seq"], event["drug"], or the first
        "...정" name token in event["text"]) and run the engine on the persona's supplements. ANY warning
        (including certainty `general` notes, stomach/alcohol notes) -> notify. Drug not resolvable -> quiet.
  supplement_added : resolve the product (event["report_no"] or the text, agent.tools.find_product: the exact match, else
        the first candidate whose full name is in the text — B2 has no confirmation step) and run the engine on
        the persona's supplements + that product. The engine always returns the product's amounts and totals (intake
        card), so a resolved product is forwarded -> notify, also when it is already in the list (no memory).
        Product not resolvable -> quiet.
  dose_due   : always notify (a clock alarm has no filter).
  stock_low  : notify (pass-through of the alarm that the rules computed; no engine involved).
  routine_check (start check, re-check after a change): run the engine on the persona's supplements (intake + warnings
        + routine spacing violations) and forward it. Persona A's engine result always has items (timing note
        iron–calcium, stomach note) -> notify; no memory of what was already reported.
  dose_taken, user_decision, unknown types : quiet (nothing to forward). Unknown types are quiet for B2 and
        notify for B1 by definition.
Both read the fixture only; they never touch the agent's state or the model.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRUG_TOKEN = re.compile(r"[가-힣A-Za-z]+정\s?[\d.]*\s?(?:mg|밀리그램|㎎)?")
ENGINE_TYPES = ("prescription_added", "prescription_ended")
ALWAYS_TYPES = ("dose_due", "stock_low")

_kb = None


def _open():
    global _kb
    if _kb is None:
        from agent.tools import open_kb
        _kb = open_kb()
    return _kb


def resolve_drug(event: dict) -> dict | None:
    """Drug the event is about (item_seq, name, atc) or None. Shared with scoring (rejected-proposal memory)."""
    from agent.tools import lookup_drug
    kb = _open()
    if event.get("item_seq"):
        row = kb.execute("select item_seq, name, atc from drugs where item_seq = ?", (event["item_seq"],)).fetchone()
        return dict(zip(("item_seq", "name", "atc"), row)) if row else None
    if event.get("atc") and not event.get("text"):     # e.g. prescription_ended given by ATC only
        row = kb.execute("select item_seq, name, atc from drugs where atc = ? order by item_seq limit 1",
                         (event["atc"],)).fetchone()
        return dict(zip(("item_seq", "name", "atc"), row)) if row else None
    names = [event["drug"]] if event.get("drug") else [m.strip() for m in DRUG_TOKEN.findall(event.get("text", ""))]
    for n in names:
        hits = lookup_drug(kb, n)
        if hits:
            return {k: hits[0][k] for k in ("item_seq", "name", "atc")}
    return None


def engine_items(drug: dict, persona: dict) -> list[dict]:
    """All engine warnings for the drug x persona supplements, unfiltered."""
    from agent.engine.checker import check
    from agent.engine.profile import Profile
    prof = Profile(age=int(persona.get("age", 55)), sex=persona.get("sex", "F"), medicines=[drug["item_seq"]])
    products = [(s["report_no"], 1.0) for s in persona["supplements"]]
    return check(_open(), prof, products)["warnings"]


def b1_always_notify(event: dict, persona: dict) -> dict:
    return {"action": "notify", "reason": "every event is notified"}


def b2_engine_passthrough(event: dict, persona: dict) -> dict:
    kind = event["type"]
    if kind in ALWAYS_TYPES:
        return {"action": "notify", "reason": f"{kind}: always forwarded"}
    if kind in ENGINE_TYPES:
        drug = resolve_drug(event)
        if not drug:
            return {"action": "silent", "reason": "drug not resolved"}
        items = engine_items(drug, persona)
        if items:
            return {"action": "notify", "reason": f"engine returned {len(items)} item(s) for {drug['atc']}",
                    "n_items": len(items)}
        return {"action": "silent", "reason": "engine returned nothing"}
    if kind == "routine_check":
        from agent.engine.checker import check
        from agent.engine.profile import Profile
        from agent.engine.routine import routine
        products = [(s["report_no"], 1.0) for s in persona["supplements"]]
        prof = Profile(age=int(persona.get("age", 55)), sex=persona.get("sex", "F"))
        res = check(_open(), prof, products)
        viol = routine(_open(), prof, products, persona.get("life"), schedule=persona.get("schedule"))["violations"]
        over = [e for e in res["ingredients"] if (e.get("limit") or {}).get("status") == "over"]
        n = len(res["warnings"]) + len(viol) + len(over)
        return ({"action": "notify", "reason": f"engine returned {n} item(s) for the supplements", "n_items": n} if n
                else {"action": "silent", "reason": "engine returned nothing"})
    if kind == "supplement_added":
        from agent.engine.checker import check
        from agent.engine.profile import Profile
        from agent.tools import find_product
        from agent.match import norm
        m = find_product(_open(), event.get("text", ""), event.get("report_no", ""))
        product = m["product"]
        if not product and m["candidates"] and norm(m["candidates"][0]["name"]) in norm(event.get("text", "")):
            product = m["candidates"][0]     # no confirmation step: takes the first product whose full name was typed
        if not product:
            return {"action": "silent", "reason": "product not resolved"}
        res = check(_open(), Profile(age=int(persona.get("age", 55)), sex=persona.get("sex", "F")),
                    [(s["report_no"], 1.0) for s in persona["supplements"]] + [(product["report_no"], 1.0)])
        n = len(res["ingredients"]) + len(res["warnings"])
        return {"action": "notify", "reason": f"engine intake/warnings for {product['report_no']} ({n} item(s))",
                "n_items": n}
    return {"action": "silent", "reason": f"{kind}: nothing to forward"}


BASELINES = {"B1 항상 알림": b1_always_notify, "B2 엔진 그대로 전달": b2_engine_passthrough}


def run_baseline(fn, fixture: dict) -> list[dict]:
    """Per-event outcomes in the same row shape the scorer reads (track, event, type, actual)."""
    rows = []
    for track in fixture["tracks"]:
        for ev in track["events"]:
            out = fn(ev, fixture["persona"])
            rows.append({"track": track["id"], "event": ev["id"], "type": ev["type"], "actual": out["action"],
                         "reason": out["reason"]})
            # gate-generated follow-ups (e.g. stock_low after a dose_taken): baselines see them as events of that type
            for kind, fu in (ev.get("followups") or {}).items():
                fev = {"id": f"{ev['id']}>{kind}", "type": kind, **{k: v for k, v in fu.items() if k != "expect"}}
                out = fn(fev, fixture["persona"])
                rows.append({"track": track["id"], "event": fev["id"], "type": kind, "actual": out["action"],
                             "reason": out["reason"]})
    return rows
