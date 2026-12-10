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
from .state import StateStore, minutes

WRITE_TOOLS = ("update_schedule", "pause_supplement", "resume_supplement", "notify", "create_refill_reminder")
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
    event_type: str | None = None
    detail: dict = field(default_factory=dict)               # the gate's detail for this event (stock, ended rx)

    def start_event(self, event_id: str, at: str | None = None, type_: str | None = None,
                    detail: dict | None = None) -> None:
        self.event_id, self.checked, self.conclusion = event_id, {}, None
        self.event_at, self.event_type, self.detail = at, type_, detail or {}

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
    changes = [{"report_no": no, "name": next(e["name"] for e in supp if e["ref"] == no),
                "from": current.get(no, []), "to": ts} for no, ts in restored.items()
               if sorted(ts) != sorted(current.get(no, []))]
    draft_id = "d-" + uuid.uuid4().hex[:8]
    plan = {"draft_id": draft_id, "entries": sorted(supp + meds, key=lambda e: e["time"]), "changes": changes,
            "ended": {k: d[k] for k in ("name", "atc", "event_id")},
            "paused_by_this_prescription": d.get("paused", []),
            "note": "처방 전 영양제 시간표로 되돌리는 안. changes가 비어 있으면 시간표는 그대로 둔다."}
    store.save_draft(draft_id, ctx.event_id or "", plan)
    return plan


def _norm_drug(text: str) -> str:
    """Name + strength + form for matching: no spaces, no '(ingredient)', mg/밀리그램/밀리그람/㎎ → 'mg'."""
    t = re.sub(r"\(.*?\)|\(.*$|\s+", "", text)
    return re.sub(r"밀리그램|밀리그람|㎎", "mg", t).lower()


def pick_drug(kb, drug_text: str) -> tuple[dict | None, list[dict]]:
    """(the one clear match, candidates). Clear = exactly one candidate whose name+strength+form equals the text's,
    or a single candidate whose name contains the text. Otherwise (None, candidates) and the caller must choose."""
    hits = lookup_drug(kb, drug_text)
    q = _norm_drug(drug_text)
    same = [h for h in hits if _norm_drug(h["name"]) == q]
    if len(same) == 1:
        return same[0], hits
    if len(hits) == 1 and q and q in _norm_drug(hits[0]["name"]):
        return hits[0], hits
    return None, hits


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


def review_rx(ctx: Context, drug_text: str, slots: list[str], days: int, start: str = "", per_dose: float = 1.0,
              item_seq: str = "") -> dict:
    """New prescription in one step: find the drug, record it, was_notified, check_conflicts, draft when spacing.
    Ambiguous or unknown drug → candidates only, nothing recorded."""
    store, kb = ctx.store, ctx.kb
    if item_seq:
        row = kb.execute("select item_seq, name, atc from drugs where item_seq = ?", (item_seq,)).fetchone()
        if not row:
            return {"status": "not_found", "error": f"item_seq {item_seq} 없음"}
        drug = {"item_seq": row[0], "name": row[1], "atc": row[2]}
    else:
        drug, hits = pick_drug(kb, drug_text)
        if not drug:
            return {"status": "ambiguous" if hits else "not_found",
                    "candidates": [{k: h[k] for k in ("item_seq", "name", "atc")} for h in hits],
                    "note": ("기록하지 않음. 처방 문자의 함량·제형과 맞는 후보의 item_seq로 다시 부르세요." if hits else
                             "허가 의약품에서 찾지 못함. 이름을 줄여 다시 부르거나 conclude(silent)로 판단 보류.")}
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
    out = {"status": "recorded", "drug": c["drug"],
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
    out["state"] = state_brief(store)
    return out


def make_tools(ctx: Context) -> list[StructuredTool]:
    store, kb = ctx.store, ctx.kb

    # --- bundled (one call instead of 3~4 sequential ones; the single tools below stay as fallback) ------------
    def review_prescription(drug_text: str, slots: list[str], days: int, start: str = "", per_dose: float = 1.0,
                            item_seq: str = "") -> str:
        """새 처방을 한 번에 점검한다: 약 찾기 → 처방 기록 → 이미 처리했는지 → 기존 엔진 충돌 점검 →
        (resolution=spacing 항목이 있으면) 시간표 수정안까지. 현재 상태(state: notify_level, 생활 시간, 영양제 id,
        시간표, 지난 거절)도 함께 준다. drug_text: 처방 문자의 약 이름 그대로(예: '씬지로이드정0.1mg').
        slots: 복용 시점 목록(예: ['아침 식전'], ['아침 식후','저녁 식후']). days: 처방 일수. start: 시작일 YYYY-MM-DD.
        status=ambiguous면 아무것도 기록하지 않고 candidates를 준다: 함량·제형이 맞는 후보의 item_seq를 넣어 다시 부른다.
        반환: drug, recorded, already_handled(was_notified), conflicts(has_specific, summary, items),
        draft(draft_id, changes, cannot_fix; 간격 항목이 없으면 null), state."""
        return _dump(review_rx(ctx, drug_text, slots, days, start, per_dose, item_seq))

    def review_event() -> str:
        """재고 부족(stock_low)·처방 종료(prescription_ended) 이벤트를 한 번에 본다. 현재 상태(state)와 함께
        stock_low면 stock(stock_status와 같음: remaining, last_dose_on, runs_out_on, visit_by, refills_registered),
        prescription_ended면 restore(draft_restore와 같음: draft_id, changes, paused_by_this_prescription)를 준다."""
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
        """기존 엔진으로 이 약(item_seq)과 지금 먹는 영양제의 충돌을 점검한다. 항목마다 등급(level), 확실도(certainty),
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
        """진행 중 처방의 복용 시각(고정)에 맞춰 영양제 시간표 수정안을 기존 엔진으로 만든다. 처방 기록 뒤에 부른다.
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
        """[승인 필요] 시간표 수정안(review_prescription의 draft, review_event의 restore, draft_schedule)을 시간표·알림 일정에 반영한다. summary: 바뀌는 시각을 사람 말로."""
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
        return _dump({"sent": True})

    def create_refill_reminder(date: str, note: str, item_seq: str = "") -> str:
        """[승인 필요] 재처방 준비 알림을 등록한다(이것이 사용자에게 가는 알림). date: 이 날까지 병원·약국에 가기
        (YYYY-MM-DD, 보통 stock_status의 visit_by). note: 언제 약이 떨어지는지, 언제까지 방문, 가져갈 것, 물어볼 것."""
        seq = item_seq or ctx.detail.get("item_seq", "")
        if not store.find_prescription(seq):
            return _dump({"error": f"진행 중 처방에 item_seq {seq!r} 없음"})
        rid = store.add_refill(seq, "reminder", date, note, ctx.event_id)
        return _dump({"created": rid, "date": date})

    fns = [review_prescription, review_event, find_drug, get_state, check_conflicts, timing_rules, was_notified, draft_schedule, record_prescription,
           stock_status, draft_restore, conclude, update_schedule, pause_supplement, resume_supplement, notify,
           create_refill_reminder]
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
