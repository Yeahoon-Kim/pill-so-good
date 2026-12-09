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

WRITE_TOOLS = ("update_schedule", "pause_supplement", "resume_supplement", "notify")
UNSPECIFIED_GAP_HOURS = 4.0   # engine routine.UNSPECIFIED_GAP (240 min) when the source gives no hours


@dataclass
class Context:
    store: StateStore
    kb: object                      # sqlite3.Connection to data/demo.sqlite (read-only)
    event_id: str | None = None
    checked: dict[str, dict] = field(default_factory=dict)    # atc -> check_conflicts summary in this event
    conclusion: dict | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def start_event(self, event_id: str) -> None:
        self.event_id, self.checked, self.conclusion = event_id, {}, None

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
    for g in by_ing.values():
        resolution = "spacing" if g["spacing_hours"] else "consult"
        consult = resolution == "consult" or not g["official_hours"]
        summary.append({**g, "products": sorted(g["products"]), "sources": sorted(g["sources"]),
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
    entries += [{"kind": "medicine", "ref": rx["item_seq"], "name": rx["name"], "time": t, "label": "처방 (고정)"}
                for rx in rxs for t in rx["times"]]
    draft_id = "d-" + uuid.uuid4().hex[:8]
    plan = {"draft_id": draft_id, "entries": sorted(entries, key=lambda e: e["time"]), "changes": changes,
            "violations_now": check_now["violations"] if check_now else [],
            "violations_after": chosen["violations"],
            "rules": chosen["rules"], "notes": [n["text"] for n in chosen["notes"]]}
    store.save_draft(draft_id, ctx.event_id or "", plan)
    return plan


def make_tools(ctx: Context) -> list[StructuredTool]:
    store, kb = ctx.store, ctx.kb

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
                      "prescriptions": [{k: r[k] for k in ("name", "atc", "slots", "times", "days", "start", "end")}
                                        for r in store.prescriptions()],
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
        changes가 비어 있으면 시간표를 바꿀 필요가 없다. update_schedule에 draft_id를 넘긴다."""
        return _dump(build_draft(ctx))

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
                                    start=start or None, raw_text="")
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
        """[승인 필요] draft_schedule 수정안을 시간표·알림 일정에 반영한다. summary: 바뀌는 시각을 사람 말로."""
        plan = store.draft(draft_id)
        if not plan:
            return _dump({"error": f"draft {draft_id} 없음"})
        version = store.set_schedule(plan["entries"])
        _mark_all("schedule", {"draft_id": draft_id, "summary": summary})
        return _dump({"applied": True, "version": version})

    def pause_supplement(supplement: str, reason: str) -> str:
        """[승인 필요] 영양제를 잠시 쉬게 한다(상담 전까지 함께 먹지 않기를 권할 때). supplement: id·이름·칸 이름."""
        s = store.supplement(supplement)
        if not s:
            return _dump({"error": f"영양제 '{supplement}' 없음"})
        _mark_all("pause", {"supplement": s["name"], "reason": reason})
        store.set_supplement_active(s["id"], False, reason, ctx.event_id)
        return _dump({"paused": s["name"]})

    def resume_supplement(supplement: str) -> str:
        """[승인 필요] 쉬던 영양제를 다시 먹도록 되돌린다."""
        s = store.supplement(supplement)
        if not s:
            return _dump({"error": f"영양제 '{supplement}' 없음"})
        store.set_supplement_active(s["id"], True)
        _mark_all("resume", {"supplement": s["name"]})
        return _dump({"resumed": s["name"]})

    def notify(message: str, level: Literal["warning", "info"], questions: list[str] | None = None) -> str:
        """[승인 필요] 사용자에게 알림을 보낸다(재현 모드에서는 기록만). message: 바뀐 시간표·권고와 출처.
        questions: 약사에게 물어볼 질문 목록(출처 포함)."""
        _mark_all("notify", {"level": level, "message": message, "questions": questions or []})
        return _dump({"sent": True})

    fns = [find_drug, get_state, check_conflicts, timing_rules, was_notified, draft_schedule, record_prescription,
           conclude, update_schedule, pause_supplement, resume_supplement, notify]
    return [StructuredTool.from_function(_serial(ctx, f)) for f in fns]


def _serial(ctx: Context, fn):
    """The model may call several tools in parallel (worker threads); they share one SQLite connection."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with ctx.lock:
            return fn(*args, **kwargs)
    return run
