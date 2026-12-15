"""Rule gate: runs before the LLM. Events whose answer is always the same end here, silent, with the reason logged.

Step 1 rule (S7): a prescription text naming a drug that was already checked and handled for the *current*
supplement set (same `notified` key: ATC × supplement-set hash) → keep the schedule, no new notification, no LLM call.
The refill is still recorded so later steps (stock, end date) see it.

S6 (no drug-specific conflict) is NOT decided here: recognising the drug in free text and checking it is the agent's
job. The runner's policy check makes sure the agent cannot act on it without a specific conflict.

Step 2 rules (same answer every time, no LLM):
- `dose_due`: remind each schedule entry due at that minute, unless it was already recorded for that slot (S3 → skipped
  with the reason), the supplement is paused, or the prescription is not running that day. action notify | skip.
- `dose_taken`: record intake for the slot it belongs to (nearest scheduled time within 3 h, or `slot`), once per slot,
  then compute the stock. If the stock is known and ≤ threshold days, and stock_low has not fired for this fill, emit a
  follow-up `stock_low` event for the agent. Unknown stock (a missed record) never fires and the reason is logged.
- `refill_registered`: the user registered a visit / refill → recorded (the agent reads it on stock_low, S9).
- `prescription_ended`: mark ended, take its dose times out of the schedule; if a supplement was paused or the schedule
  changed because of that prescription → agent (resume / restore proposal, S11); otherwise silent with the reason.

New supplement (`supplement_added`, the person types the product name from the box, or a report_no):
- the same product is already in her list (report_no, or its full name in the text) → silent with the reason;
- otherwise → agent (finding the product, reading its amounts and checking it needs interpretation).

User corrections (undo; the person's own action, so no LLM and no approval; docs/design.md section 5-1):
- `dose_untaken`: take back a "먹었어" (by `ref` = that event id, `slot`, or the latest press); stock is recomputed.
- `stock_set`: the person counted the pills; the count replaces the history before it (also the way out of "모름").
  stock_low is re-evaluated with the key stock_low|item|total|adj<id>: a new count is a new basis, fires at most once.
- `revert`: undo what one earlier event changed (schedule, supplement pause/resume, refill reminders, records), only
  where nothing later changed the same thing (otherwise a conflict is reported). Sent notifications cannot be unsent.
- `supplement_set`: set one supplement active / paused and/or its time directly.
- `prescription_cancel`: a mistaken prescription: deactivate it, take it out of the schedule, drop its records, revert
  its approved changes and forget that it was checked, so a corrected re-entry is checked again.

Start check and re-check (`routine_check`, docs/design.md section 5-5; agent/recheck.py):
- reason=start (the first event of a track): everything about the registered supplements not reported yet;
- a follow-up after a change of what / when she takes (event `new` = finding keys that appeared with the change).
  A spacing finding → agent (schedule fix draft made here, approval). Over-limit / functional findings are
  information (policy A): include_info → agent (info notification), warning_only → silent here with the reason.
  Nothing new → silent with the reason, no LLM. Reported keys are remembered so nothing is reported twice.

Daily rhythm (`life_changed`, the person edits wake / breakfast / lunch / dinner / bed; her own input, no approval):
the gate stores the new times and moves the dose times of running prescriptions that follow a meal/wake/bed slot
(slot_to_time), logging what moved. The runner then re-checks like after any change of when she takes things
(RECHECK_GATE): a new spacing/limit finding (medicine–supplement spacing included) → `routine_check` follow-up
(schedule fix draft, approval); nothing new → quiet with the reason.

Undoing a life change (`revert`, target = the life_changed event): the stored times and the dose times it moved go back
(the 'life' row in `changes` + the prescription/schedule rows), only where nothing later changed them (conflict rule as
for every revert). A `routine_check` proposal that came from the change and is still waiting for approval is withdrawn
(held, not applied; run.Session.handle); one she already approved stays applied and the reason says so (revert it
separately from its own entry).

Gate `action` uses the scored vocabulary: notify (a reminder was sent) or skip (handled quietly).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .state import StateStore


@dataclass
class GateResult:
    route: str                       # "agent" | "skip" (handled here, no LLM)
    reason: str
    detail: dict = field(default_factory=dict)
    action: str = "skip"             # when handled here: "notify" (reminder sent) | "skip"
    followups: list = field(default_factory=list)   # derived events (stock_low) to process right after


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def decide(event: dict, store: StateStore, kb=None) -> GateResult:
    kind = event["type"]
    if kind == "routine_check":
        return _routine_check(event, store, kb)
    if kind == "prescription_added":
        return _prescription(event, store)
    if kind in ("dose_due", "dose_taken", "refill_registered", "prescription_ended", "dose_untaken", "stock_set") \
            and not event.get("at"):
        return GateResult("skip", f"{kind}: 시각(at)이 없어 처리하지 않음")
    if kind == "dose_due":
        return _dose_due(event, store)
    if kind == "dose_taken":
        return _dose_taken(event, store)
    if kind == "refill_registered":
        return _refill_registered(event, store)
    if kind == "prescription_ended":
        return _prescription_ended(event, store)
    if kind in UNDO:
        with store.acting(event["id"], "user"):
            return UNDO[kind](event, store)
    if kind == "supplement_added":
        return _supplement_added(event, store)
    if kind == "wrong_item":
        with store.acting(event["id"], "user"):
            return _wrong_item(event, store)
    if kind == "stock_low":
        return GateResult("agent", "재고 부족: 재처방이 이미 등록됐는지 확인하고 준비 안내를 쓸지 에이전트가 판단", event.get("stock", {}))
    return GateResult("agent", f"{kind}: 규칙으로 정할 수 없어 에이전트가 판단")


def _prescription(event: dict, store: StateStore) -> GateResult:
    text = _norm(event.get("text", ""))
    seen = {}
    for rx in store.prescriptions(active_only=False):
        if rx["match_name"] and _norm(rx["match_name"]) in text and rx["atc"]:
            seen.setdefault(rx["atc"], rx)
    if not seen:
        return GateResult("agent", "처음 보는 약: 에이전트가 해석·점검")
    unhandled = [atc for atc in seen if not store.handled(atc)]
    if unhandled:
        names = ", ".join(seen[a]["match_name"] for a in unhandled)
        return GateResult("agent", f"본 적 있는 약({names})이지만 지금 영양제 구성으로는 점검 기록이 없음: 다시 점검")
    rx = next(iter(seen.values()))
    handled = store.handled(rx["atc"])
    kinds = sorted({f"{h['kind']}:{h['status']}" for h in handled})
    days = re.search(r"(\d+)\s*일\s*분", event.get("text", ""))
    refill = store.add_prescription(
        event_id=event["id"], item_seq=rx["item_seq"], name=rx["name"], atc=rx["atc"], ingredients=rx["ingredients"],
        per_dose=rx["per_dose"], slots=rx["slots"], days=int(days[1]) if days else rx["days"],
        start=(event.get("at") or "")[:10] or None, raw_text=event.get("text", ""), match_name=rx["match_name"])
    return GateResult(
        "skip",
        f"같은 약 재처방({rx['match_name']}, {rx['atc']}): 같은 영양제 구성으로 이미 점검·처리함"
        f"({', '.join(_handled_ko(k) for k in kinds)}; 첫 처리 이벤트 {handled[0]['event_id']}). 시간표 유지, 새 알림 없음.",
        {"atc": rx["atc"], "handled": kinds, "refill_end": refill["end"]})


_KIND_KO = {"checked": "점검", "notify": "알림", "pause": "쉬기 제안", "resume": "다시 먹기 제안", "schedule": "시간표 변경",
            "refill": "재처방 알림", "add": "영양제 추가"}
_STATUS_KO = {"propose": "제안함", "approved": "승인됨", "rejected": "거절됨", "silent": "조용히 넘김", "notify": "알림",
              "pending": "대기"}


def _handled_ko(k: str) -> str:
    """'pause:rejected' -> '쉬기 제안 거절됨' (the reason is shown to the person; codes stay in the detail dict)."""
    kind, _, status = k.partition(":")
    return f"{_KIND_KO.get(kind, kind)} {_STATUS_KO.get(status, status)}".strip()


def _supplement_added(event: dict, store: StateStore) -> GateResult:
    text, no = (event.get("text") or "").strip(), (event.get("report_no") or "").strip()
    if not text and not no:
        return GateResult("skip", "영양제 추가: 제품 이름(text)이나 신고번호(report_no)가 없어 처리하지 않음")
    q = _norm(text)
    for s in store.supplements():
        if (no and s["report_no"] == no) or (q and len(_norm(s["name"])) >= 4 and _norm(s["name"]) in q):
            state = "먹는 중" if s["active"] else f"쉬는 중({s['paused_reason'] or '이유 없음'})"
            first = store.db.execute("select event_id from changes where kind = 'supplements' and target = ? "
                                     "and before = 'null' order by id limit 1", (str(s["id"]),)).fetchone()
            return GateResult("skip", f"이미 목록에 있는 영양제({s['slot'] or s['name']}, {state}): 새로 추가하지 않음, "
                                      "알릴 것 없음", {"supplement_id": s["id"], "report_no": s["report_no"],
                                                     "name": s["name"], "added_by": first[0] if first else "setup"})
    return GateResult("agent", "새 영양제: 제품 찾기·성분 합산·약과 부딪히는지 점검을 에이전트가 함")


def _routine_check(event: dict, store: StateStore, kb) -> GateResult:
    from . import recheck
    if kb is None:
        return GateResult("skip", "점검: 지식 DB가 없어 점검하지 않음")
    start = event.get("reason") == "start"
    meds = start or bool(event.get("meds"))          # a life change moves medicine times: spacing to medicines counts
    level = store.profile().get("notify_level", "include_info")
    active = [s["slot"] or s["name"] for s in store.supplements(active_only=True)]
    now = recheck.findings(store, kb, meds=meds)
    if start:
        what = f"시작 점검(등록된 영양제 {len(active)}개: {', '.join(active)})"
        items = recheck.unreported(now, store)
    else:
        want = set(event.get("new") or [])
        what = (f"재점검(이벤트 {event.get('cause') or '?'}로 생활 시간이 바뀌어 약 시각이 옮겨짐)"
                if event.get("cause_type") == "life_changed" else
                f"재점검(이벤트 {event.get('cause') or '?'}로 먹는 영양제·시각이 바뀜)")
        items = recheck.unreported([f for f in now if f["key"] in want], store)
    detail = {"reason": "start" if start else "changed", "cause": event.get("cause"),
              "cause_type": event.get("cause_type"), "supplements": active,
              "level": level, "findings": items, "checked": len(now)}
    if not items:
        old = recheck.reported_line(store, now)
        return GateResult("skip", f"{what}: 새로 알릴 간격·상한 문제 없음" + (f" (이미 알림: {old})" if old else ""), detail)
    spacing = [f for f in items if f["kind"] == "spacing"]
    info = [f for f in items if f["kind"] != "spacing"]
    titles = "; ".join(f"{f['title']}" + (f" — {f['text']} [{f['source']}]" if f["kind"] != "spacing" else "")
                       for f in items)
    if spacing:
        plan = recheck.fix_draft(store, kb, event["id"], spacing)
        detail["draft"] = {k: plan[k] for k in ("draft_id", "changes", "notes", "cannot_fix")}
        recheck.mark(store, items, "routed", event["id"])
        return GateResult("agent", f"{what}: 영양제끼리 간격 규칙에 어긋남({'; '.join(f['title'] for f in spacing)})"
                                   + (f", 참고 정보 {len(info)}개" if info else "") + " → 시간표 수정안을 에이전트가 제안", detail)
    if level == "include_info":
        recheck.mark(store, items, "routed", event["id"])
        return GateResult("agent", f"{what}: 참고 정보({titles}) → 안내 알림을 에이전트가 작성(경고 아님)", detail)
    recheck.mark(store, items, "silent", event["id"])
    return GateResult("skip", f"{what}: 참고 정보({titles}). 알림 수준이 '경고만'이라 따로 보내지 않음"
                              "(상한 초과·기능성 기준은 경고가 아닌 참고 정보, 안 A). 다시 알리지 않음", detail)


# --- step 2 ----------------------------------------------------------------------------------------------------------

TAKEN_WINDOW_MIN = 180


def _not_due(entry: dict, store: StateStore, day: str) -> str | None:
    """Why this schedule entry is not due on `day` (None if it is)."""
    if entry["kind"] == "supplement":
        s = store.supplement(entry["ref"])
        if s and not s["active"]:
            return f"쉬는 중({s['paused_reason'] or '이유 없음'})"
        return None
    rxs = [rx for rx in store.prescriptions() if rx["item_seq"] == entry["ref"]]
    if not any((rx["start"] or day) <= day <= (rx["end"] or day) for rx in rxs):
        return "처방 기간 밖"
    return None


def _dose_due(event: dict, store: StateStore) -> GateResult:
    at = event["at"][:16]
    day, hm = at[:10], at[11:16]
    remind, skipped = [], []
    for e in store.schedule():
        if e["time"] != hm:
            continue
        item = {"kind": e["kind"], "ref": e["ref"], "name": e["name"]}
        why = _not_due(e, store, day)
        rec = None if why else store.intake_for(e["ref"], f"{day}T{hm}")
        if rec:
            why = f"이미 {rec['taken_at'][11:16]}에 먹었다고 기록됨(이벤트 {rec['event_id']})"
        (skipped.append({**item, "reason": why}) if why else remind.append(item))
    detail = {"slot": at, "reminded": remind, "skipped": skipped}
    if remind:
        names = ", ".join(r["name"] for r in remind)
        extra = f" / 건너뜀: {'; '.join(s['name'] + ' — ' + s['reason'] for s in skipped)}" if skipped else ""
        return GateResult("skip", f"{hm} 복용 알림: {names}{extra}", detail, action="notify")
    if skipped:
        return GateResult("skip", f"{hm} 알림 건너뜀: " + "; ".join(f"{s['name']} — {s['reason']}" for s in skipped),
                          detail)
    return GateResult("skip", f"{hm}에 예정된 복용 없음", detail)


def _matches(entry: dict, wanted: list[str], store: StateStore) -> bool:
    if not wanted:
        return True
    hay = [entry["ref"], entry["name"]]
    if entry["kind"] == "supplement":
        s = store.supplement(entry["ref"])
        hay += [s["slot"] or ""] if s else []
    return any(w and any(w in h or h in w for h in hay if h) for w in wanted)


def nearest_slot(store: StateStore, at: str, wanted: list[str] | None = None) -> str | None:
    """The scheduled dose time (YYYY-MM-DDTHH:MM) closest to `at` within TAKEN_WINDOW_MIN, among matching entries."""
    t = datetime.fromisoformat(at[:16])
    best = None
    for e in store.schedule():
        if not _matches(e, wanted or [], store):
            continue
        for d in (-1, 0, 1):
            cand = datetime.fromisoformat(f"{(t + timedelta(days=d)).date().isoformat()}T{e['time']}")
            if _not_due(e, store, cand.date().isoformat()):
                continue
            gap = abs((cand - t).total_seconds()) / 60
            if gap <= TAKEN_WINDOW_MIN and (best is None or gap < best[0]):
                best = (gap, cand)
    return best[1].isoformat(timespec="minutes") if best else None


def due_at(store: StateStore, slot: str) -> list[dict]:
    """Schedule entries due at that slot (what a '먹었어' for it can record), with any intake already recorded."""
    day, hm = slot[:10], slot[11:16]
    out = []
    for e in store.schedule():
        if e["time"] != hm or _not_due(e, store, day):
            continue
        rec = store.intake_for(e["ref"], slot)
        out.append({"kind": e["kind"], "ref": e["ref"], "name": e["name"],
                    "taken_at": rec["taken_at"][:16] if rec else None, "event_id": rec["event_id"] if rec else None})
    return out


def _dose_taken(event: dict, store: StateStore) -> GateResult:
    at = event["at"][:16]
    wanted = [w.strip() for w in event.get("items", []) if w.strip()]
    slot = event["slot"][:16] if event.get("slot") else nearest_slot(store, at, wanted)
    if not slot:
        return GateResult("skip", f"{at[11:16]} 근처({TAKEN_WINDOW_MIN // 60}시간 안)에 예정된 복용이 없어 기록하지 않음",
                          {"recorded": []})
    day, hm = slot[:10], slot[11:16]
    recorded, dup, not_due = [], [], []
    for e in store.schedule():
        if e["time"] != hm or not _matches(e, wanted, store):
            continue
        item = {"kind": e["kind"], "ref": e["ref"], "name": e["name"]}
        why = _not_due(e, store, day)
        if why:
            not_due.append({**item, "reason": why})
        elif store.intake_for(e["ref"], slot):
            dup.append(item)
        else:
            store.log_intake(e["kind"], e["ref"], at, slot, event["id"])
            recorded.append(item)
    parts = [f"{slot} 회차 복용 기록: " + (", ".join(r["name"] for r in recorded) or "없음")]
    if dup:
        parts.append("이미 기록됨(중복 차감 안 함): " + ", ".join(r["name"] for r in dup))
    if not_due:
        parts.append("기록 안 함: " + "; ".join(f"{r['name']} — {r['reason']}" for r in not_due))
    stocks, followups = {}, []
    for r in recorded:
        if r["kind"] == "medicine":
            _stock_check(store, r["ref"], event, parts, stocks, followups)
    return GateResult("skip", "; ".join(parts), {"slot": slot, "recorded": recorded, "duplicate": dup,
                                                "not_due": not_due, "stock": stocks}, followups=followups)


def stock_low_key(st: dict) -> str:
    """Once per fill (total received); after the person corrects the count, once per correction (a new basis)."""
    key = f"stock_low|{st['item_seq']}|{st['total_received']:g}"
    return key + (f"|adj{st['adjusted']['id']}" if st.get("adjusted") else "")


def _stock_check(store: StateStore, ref: str, event: dict, parts: list, stocks: dict, followups: list) -> None:
    st = store.stock(ref, event["at"][:16])
    if not st:
        return
    stocks[ref] = st
    threshold = store.stock_threshold()
    if st["status"] == "unknown":
        parts.append(f"재고 모름({st['name']}): {st['note']} → 재고 부족 판단 안 함")
        return
    parts.append(f"남은 {st['remaining']:g}개({st['days_left']:g}일분, 기준 {threshold:g}일)")
    key = stock_low_key(st)
    if not st.get("refill"):
        parts.append(f"재처방 대상 아님({st['refill_basis']}) → 재고 부족 판단 안 함")
        return
    if st["days_left"] <= threshold:
        if store.has_key(key):
            parts.append("재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함")
        else:
            store.mark_key(key, st["atc"], "stock_low", "fired", event["id"], st)
            followups.append({"id": f"{event['id']}>stock_low", "type": "stock_low", "at": event["at"],
                              "item_seq": ref, "atc": st["atc"], "stock": st})
            parts.append("→ stock_low 이벤트 발생")


def _refill_registered(event: dict, store: StateStore) -> GateResult:
    rx = store.find_prescription(event.get("item_seq") or event.get("atc") or event.get("drug") or "")
    if not rx:
        return GateResult("skip", "재처방 등록: 진행 중인 처방에서 약을 찾지 못해 기록하지 않음")
    store.add_refill(rx["item_seq"], "appointment", event.get("date"), event.get("note", ""), event["id"])
    return GateResult("skip", f"재처방 등록 기록: {rx['match_name']} {event.get('date', '')} {event.get('note', '')}".strip(),
                      {"item_seq": rx["item_seq"], "date": event.get("date")})


def _prescription_ended(event: dict, store: StateStore) -> GateResult:
    rx = store.find_prescription(event.get("item_seq") or event.get("atc") or event.get("drug") or "")
    if not rx:
        return GateResult("skip", "처방 종료: 진행 중인 처방에서 약을 찾지 못함")
    store.end_prescription(rx["id"])
    paused = [{"id": s["id"], "name": s["name"], "slot": s["slot"], "reason": s["paused_reason"]}
              for s in store.supplements() if not s["active"] and s["paused_event"] == rx["event_id"]]
    changed = [r for r in store.notified_rows()
               if r["kind"] == "schedule" and r["status"] == "approved" and r["event_id"] == rx["event_id"]]
    detail = {"prescription_id": rx["id"], "item_seq": rx["item_seq"], "name": rx["name"], "atc": rx["atc"],
              "event_id": rx["event_id"], "paused": paused, "schedule_changed": bool(changed),
              "schedule_before": rx["schedule_before"]}
    if not paused and not changed:
        return GateResult("skip", f"처방 종료({rx['match_name']}): 시간표에서 약을 뺌. 이 처방 때문에 쉬었던 영양제나 바꾼 시간표가"
                                  " 없어 알릴 것 없음", detail)
    what = ([f"쉬는 영양제 {', '.join(p['name'] for p in paused)}"] if paused else []) + \
           (["이 처방 때 바꾼 시간표"] if changed else [])
    return GateResult("agent", f"처방 종료({rx['match_name']}): {' / '.join(what)} → 재개·복원 제안을 에이전트가 작성", detail)


# --- user corrections (undo) -----------------------------------------------------------------------------------------

def _undo(reason: str, changes: list[dict], extra: dict | None = None, **detail) -> GateResult:
    """changes: [{what, before, after}] in words, for the screen. Nothing changed → an ordinary skip with the reason."""
    return GateResult("skip", reason, {"undo": {"changed": bool(changes), "changes": changes, **detail}, **(extra or {})})


def _thing_name(store: StateStore, kind: str, ref: str) -> str:
    if kind == "supplement":
        s = store.supplement(ref)
        return (s["slot"] or s["name"]) if s else ref
    rx = next((r for r in reversed(store.prescriptions(active_only=False)) if r["item_seq"] == ref), None)
    return rx["match_name"] if rx else ref


def _rec_matches(rec: dict, wanted: list[str], store: StateStore) -> bool:
    if not wanted:
        return True
    hay = [rec["ref"], _thing_name(store, rec["kind"], rec["ref"])]
    return any(w and any(w in h or h in w for h in hay if h) for w in wanted)


def _slot(s: str | None) -> str:
    """'2026-12-11T06:30' → '12/11 06:30'"""
    return f"{int(s[5:7])}/{int(s[8:10])} {s[11:16]}" if s and len(s) >= 16 else (s or "")


def _stock_words(st: dict | None) -> str:
    if not st:
        return "-"
    return "모름" if st["status"] == "unknown" else f"{st['remaining']:g}개"


def _dose_untaken(event: dict, store: StateStore) -> GateResult:
    at = event["at"][:16]
    wanted = [w.strip() for w in event.get("items", []) if w.strip()]
    recs = [r for r in store.intakes() if _rec_matches(r, wanted, store)]
    if event.get("ref"):
        recs, how = [r for r in recs if r["event_id"] == event["ref"]], f"'먹었어'({event['ref']})"
    elif event.get("slot"):
        recs, how = [r for r in recs if r["slot_time"] == event["slot"][:16]], f"{_slot(event['slot'][:16])} 회차"
    else:
        recs = [r for r in recs if r["taken_at"][:16] <= at]
        last = recs[-1]["event_id"] if recs else None
        recs, how = [r for r in recs if r["event_id"] == last], "마지막 '먹었어'"
    if not recs:
        return _undo(f"먹었어 취소: {how}에 해당하는 복용 기록이 없어 바꾼 것 없음", [])
    meds = sorted({r["ref"] for r in recs if r["kind"] == "medicine"})
    before = {ref: store.stock(ref, at) for ref in meds}
    for r in recs:
        store.delete_intake(r["id"])
    changes = [{"what": f"{_thing_name(store, r['kind'], r['ref'])} {_slot(r['slot_time'])} 복용 기록", "before": "먹음",
                "after": "기록 없음"} for r in recs]
    stocks = {}
    for ref in meds:
        stocks[ref] = st = store.stock(ref, at)
        changes.append({"what": f"{_thing_name(store, 'medicine', ref)} 남은 약", "before": _stock_words(before[ref]),
                        "after": _stock_words(st)})
    names = ", ".join(c["what"] for c in changes if c["before"] == "먹음")
    stock_txt = "; ".join(f"{c['what']} {c['before']} → {c['after']}" for c in changes if c["before"] != "먹음")
    return _undo(f"먹었어 취소({how}): {names} 지움" + (f"; {stock_txt}" if stock_txt else "") +
                 ". 재고는 늘어나는 쪽이라 재고 부족 판단은 다시 하지 않음", changes,
                 extra={"removed": [{k: r[k] for k in ("kind", "ref", "slot_time", "event_id")} for r in recs],
                        "stock": stocks})


def _stock_set(event: dict, store: StateStore) -> GateResult:
    rx = store.find_prescription(event.get("item_seq") or event.get("drug") or "")
    if not rx:
        return _undo("남은 개수 고치기: 진행 중인 처방에서 약을 찾지 못해 바꾼 것 없음", [])
    try:
        count = float(event.get("count"))
    except (TypeError, ValueError):
        count = -1
    if count < 0:
        return _undo(f"남은 개수 고치기: 개수가 올바르지 않음({event.get('count')!r}) → 바꾼 것 없음", [])
    at = event["at"][:16]
    before = store.stock(rx["item_seq"], at)
    store.add_stock_adjust(rx["item_seq"], count, at, event["id"])
    parts = [f"남은 개수 직접 고침({rx['match_name']}): {_stock_words(before)} → {count:g}개 ({_slot(at)} 기준, 그 전 기록은 이 개수로 대신함)"]
    stocks, followups = {}, []
    _stock_check(store, rx["item_seq"], event, parts, stocks, followups)
    res = _undo("; ".join(parts), [{"what": f"{rx['match_name']} 남은 약", "before": _stock_words(before),
                                    "after": _stock_words(stocks.get(rx["item_seq"]))}],
                extra={"stock": stocks, "item_seq": rx["item_seq"]})
    res.followups = followups
    return res


def _describe(store: StateStore, c: dict, undone: bool = True) -> dict:
    """A change row in words. undone: describe going back (after → before) instead of the original change."""
    a, b = (c["after"], c["before"]) if undone else (c["before"], c["after"])
    if c["kind"] == "schedule":
        kind, ref = c["target"].split("|", 1)
        times = lambda x: ", ".join(sorted(e["time"] for e in x)) if x else "없음"
        return {"what": f"{_thing_name(store, kind, ref)} 시간", "before": times(a), "after": times(b)}
    if c["kind"] == "supplements":
        row = a or b
        st = lambda x: "목록에 없음" if not x else "먹는 중" if x["active"] else "쉬는 중"
        return {"what": row["slot"] or row["name"], "before": st(a), "after": st(b)}
    if c["kind"] == "refills":
        row = a or b
        d = row["date"] or ""
        what = ("재처방 준비 알림" if row["kind"] == "reminder" else "진료 예약") + (f" {int(d[5:7])}/{int(d[8:10])}" if len(d) >= 10 else "")
        return {"what": what, "before": "있음" if a else "없음", "after": "있음" if b else "없음"}
    if c["kind"] == "intake_log":
        row = a or b
        return {"what": f"{_thing_name(store, row['kind'], row['ref'])} {_slot(row['slot_time'])} 복용 기록",
                "before": "먹음" if a else "기록 없음", "after": "먹음" if b else "기록 없음"}
    if c["kind"] == "stock_adjust":
        row = a or b
        on = lambda x: bool(x and x["active"])
        return {"what": f"직접 센 개수 {row['count']:g}개({_slot(row['at'])})", "before": "적용" if on(a) else "없음",
                "after": "적용" if on(b) else "없음"}
    if c["kind"] == "life":
        keys = [k for k in LIFE_KEYS if (a or {}).get(k) != (b or {}).get(k)]
        txt = lambda x: ", ".join(f"{LIFE_KO[k]} {(x or {}).get(k, '-')}" for k in keys)
        return {"what": "생활 시간", "before": txt(a), "after": txt(b)}
    if c["kind"] == "prescriptions":
        row = a or b
        if a and b and a["active"] == b["active"] and a.get("times") != b.get("times"):     # only the dose times moved
            tm = lambda x: ", ".join(sorted(json.loads(x["times"] or "[]")))
            return {"what": f"{row['match_name']} 복용 시각", "before": tm(a), "after": tm(b)}
        on = lambda x: "진행 중" if x and x["active"] else "취소·종료" if x else "없음"
        return {"what": f"처방 {row['match_name']}", "before": on(a), "after": on(b)}
    return {"what": f"{c['kind']} {c['target']}", "before": "-", "after": "-"}


def _revert_core(target: str, store: StateStore) -> tuple[list, list, list, list]:
    res = store.revert_event(target)
    store.digest_dropped = store.digest_drop(target)   # its info messages still waiting for the digest: not sent any more
    sent = [d for d in store.decisions() if d["event_id"] == target and d["tool"] == "notify" and d["decision"] == "approve"]
    sent = sent[store.digest_dropped:]                  # only what really went out cannot be unsent
    undone = [_describe(store, c) for c in res["undone"]]
    conflicts = [{**_describe(store, c, undone=False), "changed_by": c["changed_by"]} for c in res["conflicts"]]
    return undone, conflicts, res["already"], sent


def _conflict_text(conflicts: list) -> str:
    return "; ".join(f"{c['what']}: 뒤의 이벤트 {c['changed_by'] or '?'}에서 다시 바뀌어 그대로 둠" for c in conflicts)


def _revert(event: dict, store: StateStore) -> GateResult:
    target = event.get("target") or ""
    undone, conflicts, already, sent = _revert_core(target, store)
    notes = []
    if store.digest_dropped:
        notes.append(f"요약으로 미뤄 둔 알림 {store.digest_dropped}건은 보내지 않음")
    if sent:
        notes.append(f"이미 보낸 알림 {len(sent)}건은 되돌릴 수 없음(받은 알림은 그대로)")
    if conflicts:
        notes.append(_conflict_text(conflicts))
    approved = [d for d in store.decisions() if d["event_id"] == f"{target}>routine_check" and d["decision"] == "approve"]
    if approved and any(c["what"] == "생활 시간" for c in undone):
        notes.append(f"그 변경 뒤 승인한 점검 제안({target}>routine_check)은 그대로 둠(필요하면 그 항목을 따로 되돌리기)")
    tail = ("; " + "; ".join(notes)) if notes else ""
    if undone:
        return _undo(f"되돌리기({target}): " + "; ".join(f"{c['what']} {c['before']} → {c['after']}" for c in undone) + tail,
                     undone, target=target, conflicts=conflicts, sent_notifications=len(sent))
    if already and not conflicts:
        why = f"이미 되돌림(이벤트 {already[0]['reverted_by']})"
    elif conflicts:
        why = "되돌릴 수 있는 것이 없음"
    else:
        decided = [d for d in store.decisions() if d["event_id"] == target]
        if decided and all(d["decision"] == "reject" for d in decided):
            why = "거절한 제안이라 바뀐 것이 없음"
        elif sent:
            why = "상태를 바꾼 것이 없음"
        elif not any(c for c in store.changes(target)):
            why = "이 이벤트로 바뀐 상태가 없음(없는 이벤트이거나 기록·알림만 한 이벤트)"
        else:
            why = "처방 기록 자체는 되돌리기가 아니라 처방 취소로 지움"
    return _undo(f"되돌리기({target}): {why}{tail}", [], target=target, conflicts=conflicts, sent_notifications=len(sent))


def _supplement_set(event: dict, store: StateStore) -> GateResult:
    s = store.supplement(event.get("supplement") if event.get("supplement") is not None else "")
    if not s:
        return _undo(f"영양제 바꾸기: 영양제 {event.get('supplement')!r}를 찾지 못해 바꾼 것 없음", [])
    changes = []
    if event.get("active") is not None and bool(event["active"]) != bool(s["active"]):
        changes.append({"what": s["slot"] or s["name"], "before": "먹는 중" if s["active"] else "쉬는 중",
                        "after": "먹는 중" if event["active"] else "쉬는 중"})
        store.set_supplement_active(s["id"], bool(event["active"]), "사용자가 직접 쉬기", event["id"])
    if event.get("time"):
        want = event["time"] if isinstance(event["time"], list) else [event["time"]]
        want = sorted({t.strip()[:5] for t in want if re.fullmatch(r"\d{2}:\d{2}", t.strip()[:5])})
        cur = store.schedule()
        old = sorted(e["time"] for e in cur if e["kind"] == "supplement" and e["ref"] == s["report_no"])
        if want and want != old:
            label = next((e["label"] for e in cur if e["kind"] == "supplement" and e["ref"] == s["report_no"]), "")
            store.set_schedule([e for e in cur if not (e["kind"] == "supplement" and e["ref"] == s["report_no"])] +
                               [{"kind": "supplement", "ref": s["report_no"], "name": s["name"], "time": t,
                                 "label": label or "사용자가 고침"} for t in want])
            changes.append({"what": f"{s['slot'] or s['name']} 시간", "before": ", ".join(old) or "없음",
                            "after": ", ".join(want)})
    if not changes:
        return _undo(f"영양제 바꾸기({s['slot'] or s['name']}): 이미 그 상태라 바꾼 것 없음", [])
    return _undo(f"영양제 직접 고침: " + "; ".join(f"{c['what']} {c['before']} → {c['after']}" for c in changes), changes,
                 extra={"supplement_id": s["id"]})


def _prescription_cancel(event: dict, store: StateStore) -> GateResult:
    target = event.get("target")
    rx = None
    if target:
        rx = next((r for r in reversed(store.prescriptions()) if r["event_id"] == target), None)
    if rx is None and (event.get("item_seq") or event.get("drug")):
        rx = store.find_prescription(event.get("item_seq") or event.get("drug"))
    if rx is None:
        return _undo(f"처방 취소: 진행 중인 처방에서 {target or event.get('item_seq') or event.get('drug')!r}를 찾지 못해 바꾼 것 없음", [])
    undone, conflicts, notes = [], [], []
    if rx["event_id"] and rx["event_id"] != "setup":
        undone, conflicts, _, sent = _revert_core(rx["event_id"], store)
        if store.digest_dropped:
            notes.append(f"요약으로 미뤄 둔 알림 {store.digest_dropped}건은 보내지 않음")
        if sent:
            notes.append(f"이미 보낸 알림 {len(sent)}건은 되돌릴 수 없음")
        if conflicts:
            notes.append(_conflict_text(conflicts))
    others = [r for r in store.prescriptions() if r["item_seq"] == rx["item_seq"] and r["id"] != rx["id"]]
    removed = 0
    if not others:                     # this was the only fill: its "먹었어" records and counts go with it
        for r in store.intakes(rx["item_seq"]):
            store.delete_intake(r["id"])
            removed += 1
        for a in store.db.execute("select id from stock_adjust where item_seq = ? and active = 1", (rx["item_seq"],)).fetchall():
            store._write_row("stock_adjust", a[0], {**store._row("stock_adjust", a[0]), "active": 0})
    store._end_prescription(rx["id"], canceled=True)
    forgot = store.db.execute("delete from notified where event_id = ? and atc = ?", (rx["event_id"], rx["atc"] or "")).rowcount
    store.db.commit()
    changes = [{"what": f"처방 {rx['match_name']}", "before": "진행 중", "after": "취소"}] + undone
    if removed:
        changes.append({"what": f"{rx['match_name']} 복용 기록", "before": f"{removed}개", "after": "지움"})
    why = (f"처방 취소({rx['match_name']}, 처방 이벤트 {rx['event_id']}): 처방·시간표에서 뺌"
           + (f", 복용 기록 {removed}개 지움" if removed else "")
           + (", 이 처방 때 승인한 변경 되돌림(" + "; ".join(f"{c['what']} {c['before']} → {c['after']}" for c in undone) + ")"
              if undone else "")
           + (", 점검 기록을 지워 다시 입력하면 새로 점검함" if forgot else "")
           + ("; " + "; ".join(notes) if notes else ""))
    return _undo(why, changes, target=rx["event_id"], conflicts=conflicts,
                 extra={"item_seq": rx["item_seq"], "prescription_id": rx["id"]})


def _wrong_item(event: dict, store: StateStore) -> GateResult:
    """'다른 제품이에요': the record an earlier prescription / supplement event settled on is not what the person has.
    Take back what that event changed (a prescription is cancelled like prescription_cancel, a supplement add is
    reverted), then the agent runs the original input again and has the person pick from the other candidates."""
    orig, target = event.get("original") or {}, event.get("target") or ""
    item = orig.get("item") or {}
    if not item.get("id"):
        return GateResult("skip", f"다른 제품이에요: 이벤트 {target or '?'}에서 확인한 제품이 없어 바꾼 것 없음")
    changes, conflicts, notes = [], [], []
    if orig.get("type") == "prescription_added":
        rx = next((r for r in reversed(store.prescriptions()) if r["event_id"] == target), None)
        if rx:
            res = _prescription_cancel({"id": event["id"], "target": target}, store)
            changes, conflicts = res.detail["undo"]["changes"], res.detail["undo"].get("conflicts", [])
    else:
        changes, conflicts, _, sent = _revert_core(target, store)
        if sent:
            notes.append(f"이미 보낸 알림 {len(sent)}건은 되돌릴 수 없음")
    if conflicts:
        notes.append(_conflict_text(conflicts))
    done = "; ".join(f"{c['what']} {c['before']} → {c['after']}" for c in changes)
    return GateResult("agent", f"다른 제품이에요: 앞에서 확인한 '{item.get('name')}'이(가) 아님"
                      + (f" → 되돌림({done})" if done else " (그 이벤트로 바뀐 것은 없었음)")
                      + ("; " + "; ".join(notes) if notes else "") + ". 원래 입력으로 후보를 다시 보여 주고 고르게 함",
                      {"undo": {"changed": bool(changes), "changes": changes, "conflicts": conflicts, "target": target},
                       "original_type": orig.get("type"), "exclude": item.get("exclude") or [item["id"]],
                       "wrong": {"id": item["id"], "name": item.get("name")}})


# --- daily rhythm (personalization) ---------------------------------------------------------------------------------

LIFE_KEYS = ("wake", "breakfast", "lunch", "dinner", "bed")
LIFE_KO = {"wake": "기상", "breakfast": "아침", "lunch": "점심", "dinner": "저녁", "bed": "취침"}


def _life_changed(event: dict, store: StateStore) -> GateResult:
    """The person edits her daily times (event `life`: any of wake/breakfast/lunch/dinner/bed as HH:MM). Own input: no
    approval. The times are stored, dose times of running prescriptions that follow the day are recomputed (slot_to_time)
    and logged; whether this creates a new spacing problem is decided afterwards by the runner's re-check."""
    from .state import hhmm, minutes
    raw = event.get("life") or {}
    want: dict[str, str] = {}
    for k, v in raw.items():
        if k not in LIFE_KEYS:
            return GateResult("skip", f"생활 시간 바꾸기: 알 수 없는 항목 {k!r}라 바꾼 것 없음")
        if not re.fullmatch(r"\d{1,2}:\d{2}", str(v).strip()) or minutes(str(v).strip()) >= 1440 or int(str(v).strip()[-2:]) > 59:
            return GateResult("skip", f"생활 시간 바꾸기: {LIFE_KO[k]} 시각 {v!r}이(가) HH:MM 형식이 아니라 바꾼 것 없음")
        want[k] = hhmm(minutes(str(v).strip()))
    old = store.life()
    new = {**old, **want}
    order = [minutes(new[k]) for k in LIFE_KEYS if k in new]
    if not want:
        return _undo("생활 시간 바꾸기: 바꿀 시각이 없어 바꾼 것 없음", [])
    if any(a >= b for a, b in zip(order, order[1:])):
        return _undo("생활 시간 바꾸기: 하루 순서(기상 < 아침 < 점심 < 저녁 < 취침, 자정 전)가 맞지 않아 바꾼 것 없음", [])
    changes = [{"kind": "life", "key": k, "what": LIFE_KO[k], "before": old.get(k, "-"), "after": v}
               for k, v in want.items() if old.get(k) != v]
    if not changes:
        return _undo("생활 시간 바꾸기: 이미 그 시각이라 바꾼 것 없음", [])
    moved = store.apply_life(new)
    changes += [{"kind": "medicine", "what": f"{m['short']} 복용 시각", "before": ", ".join(m["from"]),
                 "after": ", ".join(m["to"])} for m in moved]
    life_txt = ", ".join(f"{c['what']} {c['before']} → {c['after']}" for c in changes if c["kind"] == "life")
    med_txt = "; ".join(f"{c['what']} {c['before']} → {c['after']}" for c in changes if c["kind"] == "medicine")
    return _undo(f"생활 시간 바꿈: {life_txt}" + (f" → 약 시각이 따라 옮겨짐({med_txt})" if med_txt else
                                                " → 따라 옮길 약 시각 없음"),
                 changes, extra={"life": new, "medicine_moved": moved})


UNDO = {"dose_untaken": _dose_untaken, "stock_set": _stock_set, "revert": _revert, "supplement_set": _supplement_set,
        "prescription_cancel": _prescription_cancel, "life_changed": _life_changed}
UNDO_FIX = {"stock_set", "supplement_set", "life_changed"}          # shown as 고침; the rest as 되돌림
