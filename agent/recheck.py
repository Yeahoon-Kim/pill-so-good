"""Start check and re-check of the supplement set (docs/design.md section 5-5).

`findings` runs the existing engine on what she takes now (active supplements at their times):
- spacing  : supplement–supplement spacing rules (timing_rules separate_from_ingredient, e.g. iron–calcium 2 h) from
             engine routine. The start check also includes supplement–medicine spacing for prescriptions already
             running; later re-checks leave that to the prescription procedure (L1, C1 own it).
- over     : ingredients above the upper limit (engine intake status "over") with what may happen (over_effect).
- functional: functional ingredients at an amount a foreign body assessed (engine functional_limit note).
Over and functional findings are information only (policy A, 2026-12-12): never a warning.

Every finding has a key. A key is remembered in `notified` (kind `recheck`) once it was reported, so it is never
reported twice. What was already there when the person started (status `baseline`) is the start check's to report;
a later re-check reports only what a change made appear.
"""
from __future__ import annotations

import uuid

from .engine.checker import check
from .engine.profile import Profile
from .engine.routine import routine
from .state import StateStore

KIND = "recheck"


def _products(store: StateStore) -> list[tuple[str, float]]:
    return [(s["report_no"], float(s["servings"])) for s in store.supplements(active_only=True)]


def _med_times(store: StateStore) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for rx in store.prescriptions():
        out[rx["item_seq"]] = sorted(set(out.get(rx["item_seq"], [])) | set(rx["times"]))
    return out


def _person(store: StateStore, meds: list[str]) -> Profile:
    p = store.profile()
    return Profile(age=int(p.get("age", 55)), sex=p.get("sex", "F"), medicines=meds)


def active_times(store: StateStore) -> dict[str, list[str]]:
    active = {s["report_no"] for s in store.supplements(active_only=True)}
    return {k: v for k, v in store.supplement_times().items() if k in active}


def _names(store: StateStore) -> dict[str, str]:
    return {s["report_no"]: s["slot"] or s["name"] for s in store.supplements()}


def _spacing_key(v: dict) -> str:
    other = v["products"][1] if len(v["products"]) > 1 else f"med:{v['medicine']}"
    return f"spacing|{v['products'][0]}|{other}|{v['source']}"


def findings(store: StateStore, kb, meds: bool = False) -> list[dict]:
    products = _products(store)
    if not products:
        return []
    med_times = _med_times(store)
    names = _names(store)
    r = routine(kb, _person(store, list(med_times)), products, store.life(), med_times, schedule=active_times(store))
    out = []
    for v in r["violations"]:
        if v.get("medicine") and not meds:
            continue
        rx = next((x for x in store.prescriptions() if x["item_seq"] == v.get("medicine")), None)
        who = [names.get(n, n) for n in v["products"]] + ([rx["match_name"]] if rx else [])
        out.append({"key": _spacing_key(v), "kind": "spacing", "products": v["products"], "medicine": v.get("medicine"),
                    "names": who, "title": " ↔ ".join(who), "text": v["text"], "source": v["source"],
                    "need_minutes": v["need_minutes"], "gap_minutes": v["gap_minutes"]})
    p = store.profile()
    intake = check(kb, Profile(age=int(p.get("age", 55)), sex=p.get("sex", "F")), products)
    for e in intake["ingredients"]:
        lim = e.get("limit")
        if not lim or lim["status"] != "over":
            continue
        eff = e.get("over_effect")
        out.append({"key": f"over|{e['ingredient']}", "kind": "over_limit", "ingredient": e["ingredient"],
                    "name": e["name"], "total": e["total"], "unit": e["unit"], "percent": lim["percent"],
                    "limit": {k: lim[k] for k in ("value", "unit", "source")},
                    "products": [u["product"] for u in e["products"]],
                    "over_effect": {"text": eff["text"], "source": eff["source"]} if eff else None,
                    "title": f"{e['name']} 합계 {e['total']:g} {e['unit']} (상한 {lim['value']:g} {lim['unit']}의 "
                             f"{lim['percent']:g}%) [{lim['source']}]",
                    "text": eff["text"] if eff else "상한을 넘음", "source": eff["source"] if eff else lim["source"]})
    for w in intake["warnings"]:
        if w["kind"] == "functional_limit":
            out.append({"key": f"functional|{w.get('ingredient')}", "kind": "functional", "ingredient": w.get("ingredient"),
                        "title": w["title"], "text": " ".join([w["text"]] + [d["text"] for d in w.get("details") or []]),
                        "source": w["source"]})
    return out


# --- what was reported ------------------------------------------------------------------------------------------

def known(store: StateStore) -> dict[str, str]:
    """key -> status (baseline | routed | silent | in_card)."""
    return {r["key"].split("|", 1)[1]: r["status"] for r in store.notified_rows() if r["kind"] == KIND}


def mark(store: StateStore, items: list[dict], status: str, event_id: str | None) -> None:
    for f in items:
        store.mark_key(f"{KIND}|{f['key']}", "", KIND, status, event_id,
                       {k: f.get(k) for k in ("kind", "title", "source")})


def baseline(store: StateStore, kb) -> None:
    """What is already there when the person starts: the start check reports it; later re-checks do not."""
    mark(store, findings(store, kb, meds=True), "baseline", "setup")


def new_after_change(before: list[dict], after: list[dict], store: StateStore) -> list[dict]:
    """Appeared with the change: not there just before, not reported, not there from the start."""
    had, seen = {f["key"] for f in before}, known(store)
    return [f for f in after if f["key"] not in had and f["key"] not in seen]


def unreported(items: list[dict], store: StateStore) -> list[dict]:
    """For the start check: everything not reported yet (what was there from the start included)."""
    seen = {k for k, s in known(store).items() if s != "baseline"}
    return [f for f in items if f["key"] not in seen]


def reported_line(store: StateStore, items: list[dict]) -> str:
    seen = {r["key"].split("|", 1)[1]: r for r in store.notified_rows() if r["kind"] == KIND}
    out = []
    for f in items:
        r = seen.get(f["key"])
        if r and r["status"] != "baseline":
            out.append(f"{f['title']}(이벤트 {r['event_id']}에서 알림)")
        elif r:
            out.append(f"{f['title']}(처음부터 있던 것: 시작 점검 대상)")
    return "; ".join(out)


# --- schedule fix: move as little as possible --------------------------------------------------------------------

def fix_draft(store: StateStore, kb, event_id: str | None, spacing: list[dict]) -> dict:
    """Keep every time as it is and let the engine re-place one product of a broken rule (the rule holder first,
    e.g. iron for iron–calcium); if one move is not enough, re-place every product involved. Paused supplements and
    medicines keep their entries."""
    products = _products(store)
    med_times = _med_times(store)
    person = _person(store, list(med_times))
    current = active_times(store)
    names = _names(store)
    targets = {f["key"] for f in spacing}
    before_keys = {_spacing_key(v) for v in routine(kb, person, products, store.life(), med_times,
                                                    schedule=current)["violations"]}
    order: list[str] = []
    for f in spacing:
        for no in f["products"]:
            if no not in order:
                order.append(no)
    tries = [[no] for no in order] + ([order] if len(order) > 1 else [])
    chosen = None
    for move in tries:
        r = routine(kb, person, products, store.life(), med_times,
                    schedule={k: v for k, v in current.items() if k not in move})
        left = {_spacing_key(v) for v in r["violations"]}
        if not (left & targets) and left <= before_keys:
            chosen = r
            break
    chosen = chosen or routine(kb, person, products, store.life(), med_times,
                               schedule={k: v for k, v in current.items() if k not in order})
    changes = []
    for it in chosen["items"]:
        new = [t["time"] for t in it["times"]]
        old = current.get(it["report_no"], [])
        if sorted(new) != sorted(old):
            changes.append({"report_no": it["report_no"], "name": it["name"], "slot": names.get(it["report_no"]),
                            "from": old, "to": new,
                            "why": [b["text"] + (f" [{b['source']}]" if b["source"] else "") for b in it["basis"]][-3:]})
    active = {it["report_no"] for it in chosen["items"]}
    entries = [{"kind": "supplement", "ref": it["report_no"], "name": it["name"], "time": t["time"],
                "label": t["label"]} for it in chosen["items"] for t in it["times"]]
    entries += [e for e in store.schedule() if e["kind"] == "medicine" or (e["kind"] == "supplement"
                                                                          and e["ref"] not in active)]
    left = [v for v in chosen["violations"] if _spacing_key(v) in targets]
    notes = [f"{f['title']}: {f['text']} [{f['source']}]" for f in spacing]
    draft_id = "d-" + uuid.uuid4().hex[:8]
    plan = {"draft_id": draft_id, "kind": "recheck", "entries": sorted(entries, key=lambda e: e["time"]),
            "changes": changes, "notes": notes, "card_notes": notes,
            "cannot_fix": [v["text"] + f" [{v['source']}]" for v in left]}
    store.save_draft(draft_id, event_id or "", plan)
    return plan


def spacing_ok(store: StateStore, kb) -> bool:
    return not [f for f in findings(store, kb) if f["kind"] == "spacing"]
