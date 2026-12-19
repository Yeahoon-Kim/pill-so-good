"""Tools of the Deep Agent (docs/design.md section 7).

Read tools may be called freely. Write tools change the user's schedule, supplements or send a notification; the
agent graph puts them behind `interrupt_on`, so they run only after the user approves. Every write marks the
`notified` table so the same drug × supplement set is not raised again.

All tools share one `Context`: the state store, the read-only knowledge DB, and what has been checked in the event
being processed (used for dedupe keys and for the "no reason, no action" policy check in the runner).
"""
from __future__ import annotations

import functools
import json
import re
import threading
import uuid
from dataclasses import dataclass, field
from typing import Literal

from langchain_core.tools import StructuredTool

from .engine.checker import check
from .engine.drugs import find_drug as engine_find_drug
from .engine.profile import Profile
from .engine.routine import routine
from . import recheck
from .match import compare_photo, drug_row, find_product, match_drug, norm_drug, product_row
from .state import StateStore, minutes

WRITE_TOOLS = ("update_schedule", "pause_supplement", "resume_supplement", "notify", "create_refill_reminder",
               "add_supplement")
CONFIRM_TOOL = "confirm_item"            # the person picks the DB record (or "목록에 없음"); behind interrupt_on too
INTERRUPT_TOOLS = WRITE_TOOLS + (CONFIRM_TOOL,)
SHORT_COURSE_DAYS = 14        # a prescription this short can pause a supplement it cannot be spaced from
UNSPECIFIED_GAP_HOURS = 4.0   # engine routine.UNSPECIFIED_GAP (240 min) when the source gives no hours


@dataclass
class Context:
    store: StateStore
    kb: object                      # sqlite3.Connection to data/demo.sqlite (read-only)
    event_id: str | None = None
    checked: dict[str, dict] = field(default_factory=dict)    # atc -> check_conflicts summary in this event
    conclusion: dict | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    event_at: str | None = None
    clock: str | None = None        # the virtual time of the person's answer (an approved notify is queued from here)
    event_type: str | None = None
    detail: dict = field(default_factory=dict)               # the gate's detail for this event (stock, ended rx)
    supp: dict | None = None        # supplement_added: what review_supplement found (status, consult, draft_id)
    event: dict = field(default_factory=dict)                 # the raw event (text, photo_read, original ...)
    item: dict | None = None        # item confirmation: {kind, status needs_confirmation|confirmed|none, candidates,
    #                                 why, mismatch, confirmed (id the person picked), record, how exact|user}

    def start_event(self, event_id: str, at: str | None = None, type_: str | None = None,
                    detail: dict | None = None, event: dict | None = None) -> None:
        self.event_id, self.checked, self.conclusion, self.supp, self.item = event_id, {}, None, None, None
        self.event_at, self.event_type, self.detail = at, type_, detail or {}
        self.event = event or {}
        self.clock = None

    def kind_of_event(self) -> str:
        """wrong_item ('다른 제품이에요') re-runs the original event's procedure."""
        if self.event_type == "wrong_item":
            return (self.event.get("original") or {}).get("type") or ""
        return self.event_type or ""

    def has_specific_conflict(self) -> bool:
        return any(c["has_specific"] for c in self.checked.values())


def open_kb(path=None):
    """Read-only knowledge DB usable from the tool worker threads (one tool call at a time per event)."""
    import sqlite3
    from pathlib import Path
    from .engine.drugs import DEFAULT_DB
    return sqlite3.connect(f"file:{Path(path or DEFAULT_DB).resolve().as_posix()}?mode=ro", uri=True,
                           check_same_thread=False)


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _person(store: StateStore, item_seqs: list[str]) -> Profile:
    p = store.profile()
    return Profile(age=int(p.get("age", 55)), sex=p.get("sex", "F"), medicines=item_seqs)


def _products(store: StateStore) -> list[tuple[str, float]]:
    return [(s["report_no"], float(s["servings"])) for s in store.supplements(active_only=True)]


def _source(kb, sid: str | None) -> dict | None:
    if not sid:
        return None
    row = kb.execute("select id, title, publisher, url from sources where id = ?", (sid,)).fetchone()
    return {"id": row[0], "title": row[1], "publisher": row[2], "url": row[3]} if row else {"id": sid}


def lookup_drug(kb, name: str, limit: int = 8) -> list[dict]:
    """engine find_drug, forgiving about strength suffixes: '타이레놀정500mg' → tries shorter prefixes until a hit."""
    q = re.sub(r"\s+", "", name).replace("mg", "밀리그램").replace("㎎", "밀리그램")
    while len(q) >= 2:
        hits = engine_find_drug(kb, q, limit)
        if hits:
            return hits
        q = q[:-1]
    return []


def conflicts(ctx: Context, item_seq: str) -> dict:
    """Engine check for one drug against the active supplements, reduced to what the decision needs.

    Only items tied to this drug count (`certainty` exact/class). The multivitamin label sentence 'consult when taking
    any medicine' (certainty general) and supplement-only notes are counted in `ignored` but never make a conflict.
    """
    kb, store = ctx.kb, ctx.store
    row = kb.execute("select item_seq, name, atc from drugs where item_seq = ?", (item_seq,)).fetchone()
    if not row:
        return {"error": f"item_seq {item_seq} 없음. find_drug로 먼저 찾으세요."}
    _, name, atc = row
    warnings = check(kb, _person(store, [item_seq]), _products(store))["warnings"]
    items, ignored = [], 0
    for w in warnings:
        specific = w["kind"] in ("ingredient_medicine", "label_medicine", "timing") and w.get("certainty") in ("exact", "class")
        if not specific:
            ignored += w["kind"] in ("label_medicine", "timing", "ingredient_medicine")
            continue
        hours = w.get("hours")
        items.append({"level": w["level"], "kind": w["kind"], "certainty": w["certainty"],
                      "ingredient": w.get("ingredient") or (w.get("also") or [{}])[0].get("ingredient"),
                      "title": w["title"], "text": w["text"], "advice": w.get("advice"), "evidence": w.get("evidence"),
                      "products": w.get("products") or ([w["product"]] if w.get("product") else []),
                      "source": _source(kb, w.get("source")),
                      "spacing_hours": (float(hours) if hours not in (None, "") else
                                        UNSPECIFIED_GAP_HOURS if w["kind"] == "timing" else None),
                      "official_hours": hours not in (None, "") if w["kind"] == "timing" else None})
    items += _same_ingredient_rx(kb, store, item_seq, name)
    items += _contraindicated_rx(kb, store, item_seq, name)
    # One line per supplement ingredient: can a time gap solve it, or does it need a pharmacist?
    by_ing: dict[str, dict] = {}
    for it in items:
        ing = it["ingredient"] or it["title"]
        g = by_ing.setdefault(ing, {"ingredient": ing, "products": set(), "level": "info", "spacing_hours": None,
                                    "official_hours": None, "sources": set()})
        g["products"].update(it["products"])
        if it["source"]:
            g["sources"].add(it["source"]["id"])
        if ["critical", "warn", "note", "info"].index(it["level"]) < ["critical", "warn", "note", "info"].index(g["level"]):
            g["level"] = it["level"]
        if it["kind"] == "timing":
            g["spacing_hours"], g["official_hours"] = it["spacing_hours"], it["official_hours"]
    summary = []
    ids = {s["name"]: s["id"] for s in store.supplements(active_only=True)}
    for g in by_ing.values():
        resolution = "spacing" if g["spacing_hours"] else "consult"
        consult = resolution == "consult" or not g["official_hours"]
        summary.append({**g, "products": sorted(g["products"]), "sources": sorted(g["sources"]),
                        "supplement_ids": sorted(ids[n] for n in g["products"] if n in ids),
                        "resolution": resolution, "needs_consult": consult})
    result = {"drug": {"item_seq": item_seq, "name": name, "atc": atc},
              "has_specific": bool(items),
              "summary": summary, "items": items, "ignored_general_or_supplement_only": ignored,
              "note": ("이 약과 직접 관련된 주의가 표에 없음(확인된 주의 없음 ≠ 안전)." if not items else
                       "resolution=spacing: 시간 간격으로 해결 가능. consult: 상담 전까지 함께 먹지 않기를 권함.")}
    ctx.checked[atc] = {"has_specific": bool(items), "summary": summary, "item_seq": item_seq, "name": name}
    return result


def _same_ingredient_rx(kb, store: StateStore, item_seq: str, name: str) -> list[dict]:
    """Another running prescription (a different product, often from another clinic) with the same active ingredient:
    taking both doubles the dose. Matched on the MFDS ingredient code, never on the name. A refill of the same product
    (same item_seq) is not a duplicate."""
    mine = dict(kb.execute("select code, name from drug_ingredients where item_seq = ?", (item_seq,)).fetchall())
    out = []
    for rx in store.prescriptions(active_only=True):
        if rx["item_seq"] == item_seq or not mine:
            continue
        shared = [mine[c] for (c,) in kb.execute("select code from drug_ingredients where item_seq = ?", (rx["item_seq"],))
                  if c in mine]
        for ing in dict.fromkeys(shared):
            out.append({"level": "warn", "kind": "duplicate_ingredient", "certainty": "exact",
                        "ingredient": f"같은 성분 {ing}", "title": f"같은 성분 중복 · {ing}",
                        "text": f"{name}와 이미 먹고 있는 {rx['name']}에 같은 성분({ing})이 들어 있어 함께 먹으면 그 성분을 두 배로 먹게 됨",
                        "advice": "새로 받은 약을 먹기 전에 처방한 의사나 약사에게 두 약을 함께 먹어도 되는지 확인",
                        "evidence": None, "products": [], "source": _source(kb, "MFDS_DRUG"),
                        "spacing_hours": None, "official_hours": None, "with_rx": rx["name"]})
    return out


def _contraindicated_rx(kb, store: StateStore, item_seq: str, name: str) -> list[dict]:
    """Another running prescription that MFDS DUR says must not be used together with this one (병용금기). A rule names
    two ingredients; a medicine can be on either side, so both directions are looked up. One line per other medicine."""
    out, seen = [], {item_seq}
    for rx in store.prescriptions(active_only=True):
        if rx["item_seq"] in seen:
            continue
        seen.add(rx["item_seq"])
        rows = kb.execute(
            "select distinct r.name, r.partner_name, r.content from drug_dur x join drug_dur y on y.rule_id = x.rule_id "
            "join dur_rules r on r.rule_id = x.rule_id where r.kind = '병용금기' and x.side = 'own' and y.side = 'partner' "
            "and ((x.item_seq = ? and y.item_seq = ?) or (x.item_seq = ? and y.item_seq = ?)) order by r.rule_id",
            (item_seq, rx["item_seq"], rx["item_seq"], item_seq)).fetchall()
        if not rows:
            continue
        pairs = list(dict.fromkeys(" + ".join(sorted((a, b))) for a, b, _ in rows))
        # the same pair is often listed twice with a short and a long reason: keep the most informative one
        why = max((re.sub(r"\s+", " ", c or "").strip() for *_, c in rows), key=len)
        out.append({"level": "critical", "kind": "contraindicated_pair", "certainty": "exact",
                    "ingredient": f"병용금기 {', '.join(pairs)}", "title": f"병용금기 · {', '.join(pairs)}",
                    "text": f"{name}와 이미 먹고 있는 {rx['name']}는 식약처가 함께 쓰지 않도록 정한 조합(병용금기: "
                            f"{', '.join(pairs)})" + (f". 이유: {why}" if why else ""),
                    "advice": "새로 받은 약을 먹기 전에 처방한 의사나 약사에게 바로 확인",
                    "evidence": None, "products": [], "source": _source(kb, "MFDS_DUR"),
                    "spacing_hours": None, "official_hours": None, "with_rx": rx["name"]})
    return out


def build_draft(ctx: Context) -> dict:
    """Engine routine for the active supplements around the fixed medicine times; diff against the current schedule."""
    store, kb = ctx.store, ctx.kb
    rxs = store.prescriptions()
    med_times = {}
    for rx in rxs:
        med_times[rx["item_seq"]] = sorted(set(med_times.get(rx["item_seq"], [])) | set(rx["times"]))
    person = _person(store, list(med_times))
    life = store.life()
    current = store.supplement_times()
    products = _products(store)
    check_now = routine(kb, person, products, life, med_times, schedule=current) if current else None
    fresh = routine(kb, person, products, life, med_times)
    keep = check_now is not None and not check_now["violations"]
    chosen = check_now if keep else fresh
    changes = []
    for it in chosen["items"]:
        new = [t["time"] for t in it["times"]]
        old = current.get(it["report_no"], [])
        if sorted(new) != sorted(old):
            changes.append({"report_no": it["report_no"], "name": it["name"], "from": old, "to": new,
                            "why": [b["text"] + (f" [{b['source']}]" if b["source"] else "") for b in it["basis"]][-3:]})
    entries = [{"kind": "supplement", "ref": it["report_no"], "name": it["name"], "time": t["time"], "label": t["label"]}
               for it in chosen["items"] for t in it["times"]]
    # one entry per drug and time even when the same drug has two active fills (a refill before the first one ends)
    entries += [{"kind": "medicine", "ref": seq, "name": next(rx["name"] for rx in rxs if rx["item_seq"] == seq),
                 "time": t, "label": "처방 (고정)"} for seq, ts in med_times.items() for t in ts]
    # Gaps the engine could not fit at any meal slot. For a short course, pausing the supplement until the
    # prescription ends is the alternative (design S10).
    by_no = {s["report_no"]: s for s in store.supplements(active_only=True)}
    by_seq = {rx["item_seq"]: rx for rx in rxs}
    cannot_fix = []
    for v in chosen["violations"]:
        rx = by_seq.get(v.get("medicine"))
        short = bool(rx and rx["days"] and rx["days"] <= SHORT_COURSE_DAYS)
        for no in v.get("products", []):
            s = by_no.get(no)
            if s:
                cannot_fix.append({"supplement_id": s["id"], "supplement": s["name"], "slot": s["slot"],
                                   "medicine": rx["name"] if rx else v.get("medicine"), "text": v["text"],
                                   "source": v.get("source"), "prescription_end": rx["end"] if rx else None,
                                   "suggestion": (f"짧은 처방({rx['days']}일): 처방 끝({rx['end']})까지 쉬기 제안"
                                                  if short else "약사와 상담")})
    draft_id = "d-" + uuid.uuid4().hex[:8]
    plan = {"draft_id": draft_id, "entries": sorted(entries, key=lambda e: e["time"]), "changes": changes,
            "violations_now": check_now["violations"] if check_now else [],
            "violations_after": chosen["violations"], "cannot_fix": cannot_fix,
            "rules": chosen["rules"], "notes": [n["text"] for n in chosen["notes"]]}
    store.save_draft(draft_id, ctx.event_id or "", plan)
    return plan


def build_restore(ctx: Context) -> dict:
    """Schedule to go back to when a prescription ended: supplement times from the version just before that
    prescription was recorded, plus the dose times of the prescriptions still running."""
    store, d = ctx.store, ctx.detail
    if not d.get("prescription_id"):
        return {"error": "이 이벤트에 끝난 처방이 없음"}
    before = store.schedule_at(d["schedule_before"] or 0)
    supp = [e for e in before if e["kind"] == "supplement"]
    meds = [e for e in store.schedule() if e["kind"] == "medicine"]
    current = store.supplement_times()
    restored: dict[str, list[str]] = {}
    for e in supp:
        restored.setdefault(e["ref"], []).append(e["time"])
    # supplements paused for another reason (e.g. a new product kept paused until a consult) keep their slot in the
    # entries but are no change to show: they stay paused whatever this restore does
    this = {p["id"] for p in d.get("paused", [])}
    kept = [s for s in store.supplements() if not s["active"] and s["id"] not in this]
    kept_nos = {s["report_no"] for s in kept}
    changes = [{"report_no": no, "name": next(e["name"] for e in supp if e["ref"] == no),
                "from": current.get(no, []), "to": ts} for no, ts in restored.items()
               if sorted(ts) != sorted(current.get(no, [])) and no not in kept_nos]
    draft_id = "d-" + uuid.uuid4().hex[:8]
    plan = {"draft_id": draft_id, "entries": sorted(supp + meds, key=lambda e: e["time"]), "changes": changes,
            "ended": {k: d[k] for k in ("name", "atc", "event_id")},
            "paused_by_this_prescription": d.get("paused", []),
            "note": "처방 전 영양제 시간표로 되돌리는 안. changes가 비어 있으면 시간표는 그대로 둔다."}
    if kept:
        plan["kept_paused"] = [{"name": s["name"], "reason": s["paused_reason"]} for s in kept]
        plan["note"] += (" kept_paused는 다른 이유로 쉬는 영양제다: 이 처방 종료와 상관없이 계속 쉬며(알림에서 빠짐), "
                         "되돌리기·알림 대상이 아니다.")
    store.save_draft(draft_id, ctx.event_id or "", plan)
    return plan


def _norm_drug(text: str) -> str:
    return norm_drug(text)


def pick_drug(kb, drug_text: str, event_text: str = "") -> tuple[dict | None, list[dict]]:
    """(the one exact match, candidates) — see agent.match.match_drug (None when the person has to confirm)."""
    m = match_drug(kb, drug_text, event_text)
    return (m["drug"] if m["match"] == "exact" else None), m["candidates"]


def state_brief(store: StateStore) -> dict:
    """What every procedure needs from get_state, compact."""
    p = store.profile()
    return {"notify_level": p.get("notify_level"), "life": p.get("life"),
            "supplements": [{k: s[k] for k in ("id", "slot", "name", "active", "paused_reason")}
                            for s in store.supplements()],
            "prescriptions": [{k: r[k] for k in ("item_seq", "name", "atc", "times", "days", "start", "end")}
                              for r in store.prescriptions()],
            "schedule": [f"{e['time']} {e['name']}" + (" (처방)" if e["kind"] == "medicine" else "")
                         for e in store.schedule()],
            "rejected": [{"tool": d["tool"], "args": json.loads(d["args"] or "{}"), "event": d["event_id"],
                          "message": d["message"]} for d in store.decisions() if d["decision"] == "reject"]}


def _photo(ctx: Context) -> dict | None:
    ev = ctx.event or {}
    if ev.get("type") == "wrong_item":
        ev = ev.get("original") or {}
    return ev.get("photo_read") if ev.get("source") == "photo" else None


def _event_text(ctx: Context) -> str:
    ev = ctx.event or {}
    return (ev.get("original") or {}).get("text", "") if ev.get("type") == "wrong_item" else ev.get("text", "")


def _needs_confirmation(ctx: Context, kind: str, candidates: list[dict], why: list[str], mismatch: list[str],
                        total: int) -> dict:
    """Nothing is recorded: the person picks the record (confirm_item) before anything is judged."""
    prev = ctx.item or {}
    ctx.item = {"kind": kind, "status": "needs_confirmation", "candidates": candidates, "why": why, "mismatch": mismatch,
                "total": total, "confirmed": None, "asked": prev.get("asked", 0)}
    return {"status": "needs_confirmation", "candidates": candidates, "why": why, "photo_mismatch": mismatch,
            "note": "기록하지 않음. 후보를 직접 고르지 말고 confirm_item(reason)을 불러 사용자에게 고르게 하세요(reason: 왜 확인이 "
                    "필요한지 한 문장). 사용자가 고르면 confirm_item 결과의 " + ("item_seq" if kind == "medicine" else "report_no")
                    + "로 이 도구를 다시 부르세요. 사용자가 '목록에 없음'을 고르면 conclude(action=\"silent\")."}


def _wrong(ctx: Context) -> tuple:
    return tuple(ctx.detail.get("exclude") or ()) if ctx.event_type == "wrong_item" else ()


def resolve_drug_item(ctx: Context, drug_text: str, item_seq: str = "") -> tuple[dict | None, dict | None]:
    """(drug row to use, None) once the record is settled (exact, or picked by the person in this event);
    (None, tool output) when the person has to confirm, or nothing was found."""
    kb = ctx.kb
    chosen = (ctx.item or {}).get("confirmed")
    if chosen and (not item_seq or item_seq == chosen):
        drug = drug_row(kb, chosen)
        ctx.item = {**ctx.item, "status": "confirmed", "how": "user", "record": drug, "mismatch": []}
        return drug, None
    m = match_drug(kb, drug_text or item_seq, _event_text(ctx), _wrong(ctx))
    if m["match"] == "none":
        ctx.item = {"kind": "medicine", "status": "none", "candidates": [], "why": m["why"]}
        return None, {"status": "not_found", "candidates": [], "why": m["why"],
                      "note": "허가 의약품에서 찾지 못함. conclude(action=\"silent\", reason=이유)로 판단 보류."}
    mismatch = compare_photo("medicine", _photo(ctx), m["drug"]) if m["match"] == "exact" else []
    forced = ["사용자가 앞에서 확인한 약이 아니라고 함"] if _wrong(ctx) else []
    if m["match"] == "exact" and item_seq and item_seq != m["drug"]["item_seq"]:
        forced.append("고른 item_seq가 처방 문자의 약과 다름")
    if m["match"] != "exact" or mismatch or forced:
        return None, _needs_confirmation(ctx, "medicine", m["candidates"], forced + m["why"] +
                                         (["사진에서 읽은 내용이 목록과 다름"] if mismatch else []), mismatch, m["total"])
    ctx.item = {"kind": "medicine", "status": "confirmed", "how": "exact", "record": m["drug"], "mismatch": []}
    return m["drug"], None


def confirmed_item(ctx: Context) -> dict | None:
    it = ctx.item or {}
    if it.get("status") != "confirmed":
        return None
    return {"how": it.get("how"), **it["record"]}


def review_rx(ctx: Context, drug_text: str, slots: list[str], days: int, start: str = "", per_dose: float = 1.0,
              item_seq: str = "") -> dict:
    """New prescription in one step: settle the drug (exact match or the person's pick), record it, was_notified,
    check_conflicts, draft when spacing. Not settled → candidates only, nothing recorded."""
    store, kb = ctx.store, ctx.kb
    drug, out = resolve_drug_item(ctx, drug_text, item_seq)
    if not drug:
        return out
    ings = [i for (i,) in kb.execute("select name from drug_ingredients where item_seq = ?", (drug["item_seq"],))]
    rx = store.add_prescription(event_id=ctx.event_id or "", item_seq=drug["item_seq"], name=drug["name"],
                                atc=drug["atc"], ingredients=ings, per_dose=per_dose, slots=slots, days=days,
                                start=start or None, raw_text="", received_at=ctx.event_at)
    handled = [{k: h[k] for k in ("kind", "status", "event_id")} for h in store.handled(drug["atc"])] \
        if drug["atc"] else []
    c = conflicts(ctx, drug["item_seq"])
    items = [{k: it[k] for k in ("level", "ingredient", "title", "text", "advice")} | {
        "source": (it["source"] or {}).get("id"), "source_title": (it["source"] or {}).get("title")}
        for it in c["items"]]
    out = {"status": "recorded", "drug": c["drug"], "confirmed_item": confirmed_item(ctx),
           "recorded": {k: rx[k] for k in ("slots", "times", "days", "start", "end")},
           "already_handled": handled,
           "conflicts": {"has_specific": c["has_specific"], "summary": c["summary"], "items": items, "note": c["note"]},
           "draft": None,
           "state": state_brief(store)}
    if any(g["resolution"] == "spacing" for g in c["summary"]):
        plan = build_draft(ctx)
        out["draft"] = {k: plan[k] for k in ("draft_id", "changes", "cannot_fix")} | {
            "violations_after": [v.get("text") for v in plan["violations_after"]]}
    return out


def review_ev(ctx: Context) -> dict:
    """stock_low: state + stock numbers. prescription_ended: state + restore draft."""
    store = ctx.store
    out: dict = {"event_type": ctx.event_type}
    if ctx.event_type == "stock_low":
        seq = ctx.detail.get("item_seq", "")
        st = store.stock(seq, ctx.event_at or "") if seq else None
        out["stock"] = ({**st, "refills_registered": [{k: r[k] for k in ("kind", "date", "note")}
                                                      for r in store.refills(seq)]}
                        if st else {"error": f"진행 중 처방에 item_seq {seq!r} 없음"})
    elif ctx.event_type == "prescription_ended":
        out["restore"] = build_restore(ctx)
    elif ctx.event_type == "routine_check":
        d = ctx.detail
        out["check"] = {"reason": d.get("reason"), "cause": d.get("cause"), "notify_level": d.get("level"),
                        "new_findings": [{k: f.get(k) for k in ("kind", "title", "text", "source", "over_effect")
                                          if f.get(k) is not None} for f in d.get("findings", [])],
                        "draft": d.get("draft"),
                        "note": ("kind=spacing은 영양제끼리(시작 점검이면 약과도) 간격 규칙 위반: draft가 시간표 수정안(이미 만든 것). "
                                 "over_limit·functional은 참고 정보(경고 아님). 모두 새로 생긴 것만 왔다.")}
    out["state"] = state_brief(store)
    return out


# --- a new supplement product (supplement_added) -------------------------------------------------------------------

def _product_ingredients(kb, report_no: str) -> list[dict]:
    return [{k: i[k] for k in ("ingredient", "name", "amount", "unit")} for i in (product_row(kb, report_no) or
                                                                               {"ingredients": []})["ingredients"]]


def _specific(w: dict) -> bool:
    """Same filter as `conflicts`: only items tied to the drug (certainty exact/class), never the general label note."""
    return w["kind"] in ("ingredient_medicine", "label_medicine", "timing") and w.get("certainty") in ("exact", "class")


def supplement_conflicts(ctx: Context, report_no: str, name: str, ings: set[str]) -> dict:
    """Engine check of each active prescription against the supplements + the new product, reduced to the items that
    involve the new product. Grouped per (drug, ingredient): spacing when a timing rule gives a gap, else consult."""
    store, kb = ctx.store, ctx.kb
    products = _products(store) + [(report_no, 1.0)]
    items, seen = [], set()
    for rx in store.prescriptions():
        if rx["item_seq"] in seen:
            continue
        seen.add(rx["item_seq"])
        for w in check(kb, _person(store, [rx["item_seq"]]), products)["warnings"]:
            if not _specific(w):
                continue
            prods = w.get("products") or ([w["product"]] if w.get("product") else [])
            ing = w.get("ingredient") or (w.get("also") or [{}])[0].get("ingredient")
            if not (name in prods or (w["kind"] == "timing" and ing in ings)):
                continue
            hours = w.get("hours")
            srcs = [_source(kb, w.get("source"))] + [_source(kb, a.get("source")) for a in w.get("also") or []]
            items.append({"drug": rx["match_name"], "item_seq": rx["item_seq"], "atc": rx["atc"], "level": w["level"],
                          "kind": w["kind"], "ingredient": ing, "title": w["title"], "text": w["text"],
                          "advice": w.get("advice"), "sources": [s for s in srcs if s],
                          "spacing_hours": (float(hours) if hours not in (None, "") else
                                            UNSPECIFIED_GAP_HOURS if w["kind"] == "timing" else None),
                          "official_hours": hours not in (None, "") if w["kind"] == "timing" else None})
    rank = ["critical", "warn", "note", "info"]
    ing_names = dict(kb.execute("select id, name_ko from ingredients"))
    groups: dict[tuple, dict] = {}
    for it in items:
        g = groups.setdefault((it["drug"], it["ingredient"] or it["title"]), {
            "drug": it["drug"], "ingredient": it["ingredient"] or it["title"],
            "name": ing_names.get(it["ingredient"], it["ingredient"] or it["title"]), "level": "info", "spacing_hours": None,
            "official_hours": None, "sources": []})
        g["sources"] += [s["id"] for s in it["sources"] if s["id"] not in g["sources"]]
        if rank.index(it["level"]) < rank.index(g["level"]):
            g["level"] = it["level"]
        if it["kind"] == "timing":
            g["spacing_hours"], g["official_hours"] = it["spacing_hours"], it["official_hours"]
    summary = []
    for g in groups.values():
        resolution = "spacing" if g["spacing_hours"] else "consult"
        summary.append({**g, "resolution": resolution, "needs_consult": resolution == "consult" or not g["official_hours"]})
    consult = [g for g in summary if g["resolution"] == "consult" and g["level"] in ("warn", "critical")]
    return {"has_specific": bool(items), "consult_warning": bool(consult), "summary": summary,
            "items": [{k: it[k] for k in ("drug", "level", "ingredient", "title", "text", "advice")} | {
                "source": it["sources"][0]["id"] if it["sources"] else None,
                "source_title": it["sources"][0].get("title") if it["sources"] else None,
                "also_sources": [s["id"] for s in it["sources"][1:]]} for it in items],
            "note": ("지금 먹는 약과 직접 관련된 주의가 표에 없음(확인된 주의 없음 ≠ 안전)." if not items else
                     "resolution=spacing: 시간 간격으로 해결(draft가 이미 반영). consult(warn·critical): 상담 전까지 "
                     "시작하지 않기(쉬는 상태로 추가)를 권함.")}


def supplement_draft(ctx: Context, report_no: str, name: str, category: str) -> dict:
    """Engine routine with the current supplement times kept as they are: the new product gets the slot that fits its
    label, meal rules and spacing from the fixed medicine times and the other products."""
    store, kb = ctx.store, ctx.kb
    med_times: dict[str, list[str]] = {}
    for rx in store.prescriptions():
        med_times[rx["item_seq"]] = sorted(set(med_times.get(rx["item_seq"], [])) | set(rx["times"]))
    current = store.supplement_times()
    products = _products(store) + [(report_no, 1.0)]
    r = routine(kb, _person(store, list(med_times)), products, store.life(), med_times, schedule=current)
    item = next(i for i in r["items"] if i["report_no"] == report_no)
    rules = [x for x in r["rules"] if name in x["title"]]
    violations = [v for v in r["violations"] if report_no in v.get("products", [])]
    times = [{"time": t["time"], "label": t["label"]} for t in item["times"]]
    draft_id = "d-" + uuid.uuid4().hex[:8]
    plan = {"draft_id": draft_id, "kind": "add_supplement", "report_no": report_no, "name": name, "slot": category,
            "times": times,
            "why": [b["text"] + (f" [{b['source']}]" if b["source"] else "") for b in item["basis"]],
            "spacing_rules": [f"{x['title']}: {x['minutes'] // 60}시간 [{x['source']}]" if x["minutes"] % 60 == 0 else
                              f"{x['title']}: {x['minutes']}분 [{x['source']}]" for x in rules],
            "violations": [v["text"] + (f" [{v['source']}]" if v.get("source") else "") for v in violations],
            "entries": [{"kind": "supplement", "ref": report_no, "name": name, "time": t["time"], "label": t["label"]}
                        for t in times]}
    store.save_draft(draft_id, ctx.event_id or "", plan)
    return plan


def resolve_product_item(ctx: Context, product_text: str, report_no: str = "") -> tuple[dict | None, dict | None]:
    """Same as resolve_drug_item for a supplement product (whole MFDS catalog)."""
    kb = ctx.kb
    chosen = (ctx.item or {}).get("confirmed")
    if chosen and (not report_no or report_no == chosen):
        p = product_row(kb, chosen)
        ctx.item = {**ctx.item, "status": "confirmed", "how": "user", "record": p, "mismatch": []}
        return p, None
    ev_no = ((ctx.event.get("original") or {}) if ctx.event_type == "wrong_item" else ctx.event).get("report_no") or ""
    if ev_no in _wrong(ctx):          # the number read from the box was the wrong product: search by the name instead
        ev_no = ""
    text = "" if ev_no else (_event_text(ctx) or product_text)      # the person's words, not the model's rewrite
    if not ev_no and not text and report_no:      # nothing typed to compare with: the number is the input
        ev_no = report_no
    m = find_product(kb, text, ev_no, _wrong(ctx))
    picked = []
    if report_no and m["match"] == "exact" and m["product"]["report_no"] != report_no:
        picked = ["고른 신고번호가 입력한 제품과 다름"]
    if m["match"] == "none":
        ctx.item = {"kind": "supplement", "status": "none", "candidates": [], "why": m["why"]}
        return None, {"status": "not_found", "candidates": [], "why": m["why"],
                      "note": "신고된 건강기능식품 목록에서 찾지 못함. conclude(action=\"silent\", reason=이유)로 판단 보류."}
    mismatch = compare_photo("supplement", _photo(ctx), m["product"]) if m["match"] == "exact" else []
    forced = (["사용자가 앞에서 확인한 제품이 아니라고 함"] if _wrong(ctx) else []) + picked
    if m["match"] != "exact" or mismatch or forced:
        return None, _needs_confirmation(ctx, "supplement", m["candidates"], forced + m["why"] +
                                         (["사진에서 읽은 내용이 목록과 다름"] if mismatch else []), mismatch, m["total"])
    ctx.item = {"kind": "supplement", "status": "confirmed", "how": "exact", "record": m["product"], "mismatch": []}
    return m["product"], None


def review_supp(ctx: Context, product_text: str = "", report_no: str = "") -> dict:
    """New supplement in one step: find the product, its ingredients and daily amounts, totals with what she takes
    (overlaps, upper limits: engine intake), conflicts with active prescriptions (engine), a slot draft. Records nothing."""
    store, kb = ctx.store, ctx.kb
    product, out = resolve_product_item(ctx, product_text, report_no)
    if not product:
        ctx.supp = {"status": out["status"]}
        return out
    no, name = product["report_no"], product["name"]
    label = (kb.execute("select intake_text from products where report_no = ?", (no,)).fetchone() or [""])[0]
    have = next((s for s in store.supplements() if s["report_no"] == no), None)
    if have:
        ctx.supp = {"status": "already_taking"}
        return {"status": "already_taking", "product": {"report_no": no, "name": name},
                "supplement": {k: have[k] for k in ("id", "slot", "active", "paused_reason")},
                "note": "이미 목록에 있는 제품. 새로 추가하지 않음 → conclude(silent)."}
    ings = _product_ingredients(kb, no)
    p = store.profile()
    intake = check(kb, Profile(age=int(p.get("age", 55)), sex=p.get("sex", "F")), _products(store) + [(no, 1.0)])
    mine = {i["ingredient"] for i in ings if i["ingredient"]}
    totals = []
    for e in intake["ingredients"]:
        if e["ingredient"] not in mine:
            continue
        lim = e.get("limit")
        totals.append({"ingredient": e["ingredient"], "name": e["name"], "total": e["total"], "unit": e["unit"],
                       "products": [{"name": u["product"], "amount": u["amount"]} for u in e["products"]],
                       "overlap": e["product_count"] >= 2,
                       "limit": {k: lim[k] for k in ("value", "unit", "percent", "status", "source")} if lim else None}
                      # core #238: what may happen above the limit (info only, not a warning), only when over
                      | ({"over_effect": e["over_effect"]} if e.get("over_effect") else {}))
    # core #239: functional ingredients the new product adds to, at an amount a foreign body assessed (level note, info)
    functional = [{"ingredient": w["ingredient"], "title": w["title"], "text": w["text"], "source": w["source"],
                   "details": w.get("details") or []}
                  for w in intake["warnings"] if w["kind"] == "functional_limit" and w.get("ingredient") in mine]
    conf = supplement_conflicts(ctx, no, name, mine)
    draft = supplement_draft(ctx, no, name, product["category"] or name)
    info = [f"참고 · {t['name']} 합계 {t['total']:g} {t['unit']}(상한의 {t['limit']['percent']:g}%) — 상한을 넘으면: "
            f"{t['over_effect']['text']} [{t['over_effect']['source']}]" for t in totals if t.get("over_effect")]
    info += [f"참고 · {n['title']} — {n['text']} [{n['source']}]" for n in functional]
    if info:                    # the approval card shows these lines whatever the summary says (info, not a warning)
        store.save_draft(draft["draft_id"], ctx.event_id or "", {**draft, "card_notes": info})
    ctx.supp = {"status": "found", "report_no": no, "consult_warning": conf["consult_warning"],
                "has_specific": conf["has_specific"], "draft_id": draft["draft_id"]}
    return {"status": "found", "confirmed_item": confirmed_item(ctx),
            "product": {"report_no": no, "name": name, "manufacturer": product["manufacturer"],
                        "category": product["category"], "label_directions": label},
            "ingredients": ings,
            "totals": totals,
            "overlap": [t["name"] for t in totals if t["overlap"]],
            "over_limit": [t["name"] for t in totals if t["limit"] and t["limit"]["status"] != "within"],
            "conflicts": conf,
            "draft": {k: draft[k] for k in ("draft_id", "times", "why", "spacing_rules", "violations")},
            "state": state_brief(store)} | ({"functional_notes": functional} if functional else {})


def make_tools(ctx: Context) -> list[StructuredTool]:
    store, kb = ctx.store, ctx.kb

    # --- bundled (one call instead of 3~4 sequential ones; the single tools below stay as fallback) ------------
    def review_prescription(drug_text: str, slots: list[str], days: int, start: str = "", per_dose: float = 1.0,
                            item_seq: str = "") -> str:
        """새 처방을 한 번에 점검한다: 약 찾기 → 처방 기록 → 이미 처리했는지 → 점검 엔진 충돌 점검 →
        (resolution=spacing 항목이 있으면) 시간표 수정안까지. 현재 상태(state: notify_level, 생활 시간, 영양제 id,
        시간표, 지난 거절)도 함께 준다. drug_text: 처방 문자의 약 이름 그대로(예: '씬지로이드정0.1mg').
        slots: 복용 시점 목록(예: ['아침 식전'], ['아침 식후','저녁 식후']). days: 처방 일수. start: 시작일 YYYY-MM-DD.
        status=ambiguous면 아무것도 기록하지 않고 candidates를 준다: 함량·제형이 맞는 후보의 item_seq를 넣어 다시 부른다.
        반환: drug, recorded, already_handled(was_notified), conflicts(has_specific, summary, items),
        draft(draft_id, changes, cannot_fix; 간격 항목이 없으면 null), state."""
        return _dump(review_rx(ctx, drug_text, slots, days, start, per_dose, item_seq))

    def review_supplement(product_text: str = "", report_no: str = "") -> str:
        """새 영양제(supplement_added)를 한 번에 점검한다(아무것도 기록하지 않음): 제품 찾기 → 성분·하루 함량 →
        지금 먹는 영양제와 합친 총량(겹치는 성분, 상한 대비 %: 점검 엔진) → 진행 중 처방과 부딪히는지(점검 엔진, 출처 id) →
        시간표에 넣을 시각 안(draft: 라벨·식사 규칙·간격 규칙, 다른 시각은 그대로). product_text: 상자에 적힌 제품 이름 그대로.
        status=ambiguous면 candidates의 report_no로 다시 부른다. not_found·already_taking이면 conclude(silent).
        반환: product, ingredients, totals(total, limit.percent·status, overlap, 상한 초과면 over_effect{text, source}),
        overlap, over_limit, functional_notes(있을 때만: 외국 공식 평가 양에 닿은 기능성 성분, 참고 정보),
        conflicts(has_specific, consult_warning, summary[drug, ingredient, level, resolution, sources], items), draft
        (draft_id, times, why, spacing_rules, violations), state."""
        return _dump(review_supp(ctx, product_text, report_no))

    def review_event() -> str:
        """재고 부족(stock_low)·처방 종료(prescription_ended)·영양제 점검(routine_check) 이벤트를 한 번에 본다. 현재
        상태(state)와 함께 stock_low면 stock(stock_status와 같음: remaining, last_dose_on, runs_out_on, visit_by,
        refills_registered), prescription_ended면 restore(draft_restore와 같음: draft_id, changes,
        paused_by_this_prescription), routine_check면 check(new_findings: 새로 생긴 간격 위반·참고 정보와 출처,
        draft: 간격 위반을 고치는 시간표 수정안 draft_id·changes·notes)를 준다."""
        return _dump(review_ev(ctx))

    # --- read ------------------------------------------------------------------------------------------------
    def find_drug(name: str) -> str:
        """허가 의약품 후보 찾기. 처방 문자에 적힌 약 이름(예: '씬지로이드정0.1mg')을 그대로 넣어도 된다.
        반환: item_seq, 이름, ATC 코드, 성분. 처방 문자와 함량·제형이 맞는 후보를 고른다."""
        return _dump(lookup_drug(kb, name))

    def get_state() -> str:
        """현재 상태: 프로필(생활 시간, 알림 수준 notify_level), 영양제(복용/쉬는 중), 진행 중 처방, 현재 시간표, 지난 거절."""
        p = store.profile()
        return _dump({"profile": p,
                      "supplements": [{k: s[k] for k in ("id", "slot", "name", "report_no", "active", "paused_reason")}
                                      for s in store.supplements()],
                      "prescriptions": [{k: r[k] for k in ("item_seq", "name", "atc", "slots", "times", "days", "start",
                                                           "end")} for r in store.prescriptions()],
                      "refills_registered": [{k: r[k] for k in ("item_seq", "kind", "date", "note")}
                                             for r in store.refills()],
                      "schedule": store.schedule(),
                      "rejected": [{"tool": d["tool"], "args": json.loads(d["args"] or "{}"), "event": d["event_id"]}
                                   for d in store.decisions() if d["decision"] == "reject"]})

    def check_conflicts(item_seq: str) -> str:
        """점검 엔진으로 이 약(item_seq)과 지금 먹는 영양제의 충돌을 점검한다. 항목마다 등급(level), 확실도(certainty),
        근거, 출처(id·제목), 간격 시간(spacing_hours)이 있고, summary에 성분별 해결 방법(resolution: spacing|consult)이 있다.
        has_specific=false면 이 약과 직접 관련된 주의가 없다."""
        return _dump(conflicts(ctx, item_seq))

    def timing_rules(atc: str = "", ingredient: str = "") -> str:
        """복용 간격 규칙 원문(약 ATC 계열 또는 영양제 성분 기준): 몇 시간 띄우는지, 조언, 출처."""
        rows = kb.execute("select ingredient_id, rule, target, hours, condition_ko, advice_ko, source from timing_rules")
        out = [{"ingredient": r[0], "rule": r[1], "target": r[2], "hours": r[3], "condition": r[4], "advice": r[5],
                "source": _source(kb, r[6])} for r in rows
               if (atc and r[1] == "separate_from_atc" and atc.startswith(r[2] or "~")) or (ingredient and r[0] == ingredient)]
        return _dump(out)

    def was_notified(atc: str) -> str:
        """이 약(ATC)을 지금 영양제 구성으로 이미 점검·알림·제안했는지, 사용자가 거절했는지."""
        return _dump({"atc": atc, "handled": store.handled(atc),
                      "rejected": [d for d in store.decisions() if d["decision"] == "reject"]})

    def draft_schedule() -> str:
        """진행 중 처방의 복용 시각(고정)에 맞춰 영양제 시간표 수정안을 점검 엔진으로 만든다. 처방 기록 뒤에 부른다.
        changes가 비어 있으면 시간표를 바꿀 필요가 없다. update_schedule에 draft_id를 넘긴다.
        cannot_fix: 어느 식사 시간대로도 간격을 맞출 수 없는 영양제(supplement_id, 처방 끝 날짜, suggestion)."""
        return _dump(build_draft(ctx))

    def stock_status(item_seq: str = "") -> str:
        """약의 남은 개수(받은 총 개수 − 복용 기록): status known|unknown, remaining, days_left, last_dose_on(마지막으로
        먹을 수 있는 날), runs_out_on(약이 없는 첫날), visit_by(권장 방문일), 이미 등록된 재처방(refills_registered).
        item_seq를 비우면 이 이벤트의 약."""
        seq = item_seq or ctx.detail.get("item_seq", "")
        st = store.stock(seq, ctx.event_at or "") if seq else None
        if not st:
            return _dump({"error": f"진행 중 처방에 item_seq {seq!r} 없음"})
        return _dump({**st, "refills_registered": [{k: r[k] for k in ("kind", "date", "note")}
                                                   for r in store.refills(seq)]})

    def draft_restore() -> str:
        """처방이 끝났을 때(prescription_ended) 그 처방 전 영양제 시간표로 되돌리는 수정안과, 그 처방 때문에 쉬던
        영양제 목록(paused_by_this_prescription, id 포함)을 준다. changes가 있으면 update_schedule에 draft_id를 넘긴다."""
        return _dump(build_restore(ctx))

    # --- internal record (user's own input; no external effect) ---------------------------------------------
    def record_prescription(item_seq: str, slots: list[str], days: int, per_dose: float = 1.0,
                            start: str = "") -> str:
        """처방 문자를 해석한 결과를 상태에 기록한다(외부 영향 없음). slots는 복용 시점 목록, 예: ['아침 식전'],
        ['아침 식후','저녁 식후']. days는 처방 일수, start는 시작일 YYYY-MM-DD."""
        row = kb.execute("select item_seq, name, atc from drugs where item_seq = ?", (item_seq,)).fetchone()
        if not row:
            return _dump({"error": f"item_seq {item_seq} 없음"})
        ings = [i for (i,) in kb.execute("select name from drug_ingredients where item_seq = ?", (item_seq,))]
        rx = store.add_prescription(event_id=ctx.event_id or "", item_seq=row[0], name=row[1], atc=row[2],
                                    ingredients=ings, per_dose=per_dose, slots=slots, days=days,
                                    start=start or None, raw_text="", received_at=ctx.event_at)
        return _dump({"recorded": {k: rx[k] for k in ("name", "atc", "slots", "times", "days", "start", "end")}})

    def conclude(action: Literal["propose", "notify", "silent"], reason: str) -> str:
        """이 이벤트의 최종 판단을 기록한다(마지막에 꼭 한 번). action: propose(시간표·쉬기 제안), notify(알림만),
        silent(아무것도 안 함). reason: 근거나 침묵 사유 한두 문장."""
        ctx.conclusion = {"action": action, "reason": reason}
        for atc in ctx.checked:
            store.mark(atc, "checked", action, ctx.event_id, {"reason": reason})
        return "기록됨"

    # --- write (behind interrupt_on) -------------------------------------------------------------------------
    def _mark_all(kind: str, detail) -> None:
        for atc in ctx.checked:
            store.mark(atc, kind, "approved", ctx.event_id, detail)

    def update_schedule(draft_id: str, summary: str) -> str:
        """[승인 필요] 시간표 수정안(review_prescription의 draft, review_event의 restore·check.draft, draft_schedule)을 시간표·알림 일정에 반영한다. summary: 바뀌는 시각을 사람 말로."""
        plan = store.draft(draft_id)
        if not plan:
            return _dump({"error": f"draft {draft_id} 없음"})
        version = store.set_schedule(plan["entries"])
        _mark_all("schedule", {"draft_id": draft_id, "summary": summary})
        return _dump({"applied": True, "version": version})

    def pause_supplement(supplement_id: int, reason: str) -> str:
        """[승인 필요] 영양제를 잠시 쉬게 한다(상담 전까지 함께 먹지 않기를 권할 때, 짧은 처방 기간 동안).
        supplement_id: state.supplements의 영양제 id(정수). 충돌 summary의 supplement_ids에도 있다."""
        s = store.supplement(supplement_id)
        if not s:
            return _dump({"error": f"영양제 id {supplement_id!r} 없음. get_state의 supplements[].id를 쓰세요."})
        _mark_all("pause", {"supplement": s["name"], "reason": reason})
        store.set_supplement_active(s["id"], False, reason, ctx.event_id)
        return _dump({"paused": s["name"]})

    def resume_supplement(supplement_id: int) -> str:
        """[승인 필요] 쉬던 영양제를 다시 먹도록 되돌린다. supplement_id: state.supplements의 영양제 id(정수)."""
        s = store.supplement(supplement_id)
        if not s:
            return _dump({"error": f"영양제 id {supplement_id!r} 없음. get_state의 supplements[].id를 쓰세요."})
        store.set_supplement_active(s["id"], True)
        _mark_all("resume", {"supplement": s["name"]})
        return _dump({"resumed": s["name"]})

    def notify(message: str, level: Literal["warning", "info"], questions: list[str] | None = None) -> str:
        """[승인 필요] 사용자에게 알림을 보낸다(재현 모드에서는 기록만). message: 바뀐 시간표·권고와 출처.
        questions: 약사에게 물어볼 질문 목록(출처 포함)."""
        _mark_all("notify", {"level": level, "message": message, "questions": questions or []})
        when = ctx.clock or ctx.event_at
        if level == "info" and when and store.digest()["on"]:      # she asked for non-urgent ones in one digest (agent/digest.py)
            q = store.digest_enqueue(ctx.event_id, when, message, questions)
            return _dump({"queued": True, "deliver_at": q["due"], "note": "사용자 설정으로 급하지 않은 안내는 요약에 모아 보냄. 다시 보내지 말 것."})
        return _dump({"sent": True})

    def create_refill_reminder(date: str, note: str, item_seq: str = "") -> str:
        """[승인 필요] 재처방 준비 알림을 등록한다(이것이 사용자에게 가는 알림). date: 이 날까지 병원·약국에 가기
        (YYYY-MM-DD, 보통 stock_status의 visit_by). note: 언제 약이 떨어지는지, 언제까지 방문, 가져갈 것, 물어볼 것."""
        seq = item_seq or ctx.detail.get("item_seq", "")
        if not store.find_prescription(seq):
            return _dump({"error": f"진행 중 처방에 item_seq {seq!r} 없음"})
        rid = store.add_refill(seq, "reminder", date, note, ctx.event_id)
        return _dump({"created": rid, "date": date})

    def add_supplement(draft_id: str, summary: str, paused_reason: str = "") -> str:
        """[승인 필요] 새 영양제를 목록과 시간표(복용 알림)에 넣는다. draft_id: review_supplement의 draft.draft_id.
        summary: 한 줄(예: "칼슘마그네슘 19:00 저녁 식사와 함께, 씬지로이드와 4시간 [ODS_SCOOP2011]").
        paused_reason: 상담이 필요한 주의(consult, warn·critical)가 있으면 반드시 적는다 → 쉬는 상태로 추가
        (예: "와파린 복용 중: 상담 전까지 시작하지 않기"). 비우면 바로 먹는 상태로 추가."""
        plan = store.draft(draft_id)
        if not plan or plan.get("kind") != "add_supplement":
            return _dump({"error": f"draft {draft_id} 없음. review_supplement의 draft.draft_id를 쓰세요."})
        if any(s["report_no"] == plan["report_no"] for s in store.supplements()):
            return _dump({"error": "이미 목록에 있는 영양제"})
        paused = (paused_reason or "").strip()
        before = recheck.findings(store, kb)
        sid = store.add_supplement_logged(plan["report_no"], plan["name"], plan["slot"], active=not paused,
                                          reason=paused or None, event_id=ctx.event_id)
        current = store.schedule()
        store.set_schedule([e for e in current if not (e["kind"] == "supplement" and e["ref"] == plan["report_no"])]
                           + [{**e, "label": e["label"] or "새 영양제"} for e in plan["entries"]])
        # Adding it was checked against every active prescription (review_supplement): with the new supplement set,
        # those drugs count as checked, so a later refill of the same drug is not re-asked.
        for rx in store.prescriptions():
            if rx["atc"] and not store.handled(rx["atc"]):
                store.mark(rx["atc"], "checked", "supplement_added", ctx.event_id,
                           {"reason": f"{plan['name']} 추가 때 점검", "summary": summary})
        store.mark_key(f"supplement|{plan['report_no']}", "", "supplement", "paused" if paused else "approved",
                       ctx.event_id, {"summary": summary, "paused_reason": paused})
        # What this product brings (over limit, functional amount) was on the approval card: reported, not again.
        recheck.mark(store, recheck.new_after_change(before, recheck.findings(store, kb), store), "in_card",
                     ctx.event_id)
        return _dump({"added": plan["name"], "id": sid, "times": [t["time"] for t in plan["times"]],
                      "status": "쉬는 중" if paused else "먹는 중"})

    def confirm_item(reason: str) -> str:
        """[사용자 확인] review_prescription·review_supplement가 status=needs_confirmation을 주면 부른다. 사용자가 후보
        (이름·제조사·함량/성분·품목기준코드 또는 신고번호) 중에서 고르거나 '목록에 없음'을 고른다. 후보는 도구 결과의 것이 그대로
        사용자에게 보이므로 넘기지 않는다. 직접 고르지 않는다. reason: 왜 확인이 필요한지 한 문장(사용자가 읽음).
        결과의 confirmed(item_seq 또는 report_no)로 review 도구를 다시 불러 원래 절차를 잇는다."""
        it = ctx.item or {}
        chosen = it.get("confirmed")
        cand = next((c for c in it.get("candidates", []) if chosen and chosen in (c.get("item_seq"), c.get("report_no"))),
                    None)
        if not cand:
            return _dump({"error": "사용자가 고른 후보가 없음. conclude(action=\"silent\")로 판단 보류."})
        med = it.get("kind") == "medicine"
        return _dump({"confirmed": cand, "next": (f"review_prescription(drug_text, slots, days, start, item_seq=\"{chosen}\")"
                      if med else f"review_supplement(report_no=\"{chosen}\")") + "를 다시 불러 원래 절차를 이어 가세요."})

    fns = [review_prescription, review_event, review_supplement, confirm_item, find_drug, get_state, check_conflicts, timing_rules, was_notified, draft_schedule, record_prescription,
           stock_status, draft_restore, conclude, update_schedule, pause_supplement, resume_supplement, notify,
           create_refill_reminder, add_supplement]
    # conclude ends the run (return_direct): the user never reads a closing summary, and skipping it saves a
    # model call (~4 s) on every agent event, including the resume after an approval.
    return [StructuredTool.from_function(_serial(ctx, f), return_direct=f is conclude) for f in fns]


def _serial(ctx: Context, fn):
    """The model may call several tools in parallel (worker threads); they share one SQLite connection."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with ctx.lock:
            return fn(*args, **kwargs)
    return run
