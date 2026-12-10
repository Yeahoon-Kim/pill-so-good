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

Gate `action` uses the scored vocabulary: notify (a reminder was sent) or skip (handled quietly).
"""
from __future__ import annotations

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


def decide(event: dict, store: StateStore) -> GateResult:
    kind = event["type"]
    if kind == "prescription_added":
        return _prescription(event, store)
    if kind in ("dose_due", "dose_taken", "refill_registered", "prescription_ended") and not event.get("at"):
        return GateResult("skip", f"{kind}: 시각(at)이 없어 처리하지 않음")
    if kind == "dose_due":
        return _dose_due(event, store)
    if kind == "dose_taken":
        return _dose_taken(event, store)
    if kind == "refill_registered":
        return _refill_registered(event, store)
    if kind == "prescription_ended":
        return _prescription_ended(event, store)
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
        f"({', '.join(kinds)}; 첫 처리 이벤트 {handled[0]['event_id']}). 시간표 유지, 새 알림 없음.",
        {"atc": rx["atc"], "handled": kinds, "refill_end": refill["end"]})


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


def _dose_taken(event: dict, store: StateStore) -> GateResult:
    at = event["at"][:16]
    wanted = [w.strip() for w in event.get("items", []) if w.strip()]
    if event.get("slot"):
        slot = event["slot"][:16]
    else:
        t = datetime.fromisoformat(at)
        best = None
        for e in store.schedule():
            if not _matches(e, wanted, store):
                continue
            for d in (-1, 0, 1):
                cand = datetime.fromisoformat(f"{(t + timedelta(days=d)).date().isoformat()}T{e['time']}")
                if _not_due(e, store, cand.date().isoformat()):
                    continue
                gap = abs((cand - t).total_seconds()) / 60
                if gap <= TAKEN_WINDOW_MIN and (best is None or gap < best[0]):
                    best = (gap, cand)
        if not best:
            return GateResult("skip", f"{at[11:16]} 근처({TAKEN_WINDOW_MIN // 60}시간 안)에 예정된 복용이 없어 기록하지 않음",
                              {"recorded": []})
        slot = best[1].isoformat(timespec="minutes")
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
    threshold = store.stock_threshold()
    for r in recorded:
        if r["kind"] != "medicine":
            continue
        st = store.stock(r["ref"], at)
        if not st:
            continue
        stocks[r["ref"]] = st
        if st["status"] == "unknown":
            parts.append(f"재고 모름({st['name']}): {st['note']} → 재고 부족 판단 안 함")
            continue
        parts.append(f"남은 {st['remaining']:g}개({st['days_left']:g}일분, 기준 {threshold:g}일)")
        key = f"stock_low|{r['ref']}|{st['total_received']:g}"
        if st.get("short_course"):
            parts.append(f"재처방 대상 아님({st['short_course']}) → 재고 부족 판단 안 함")
            continue
        if st["days_left"] <= threshold:
            if store.has_key(key):
                parts.append("재고 부족 알림은 이번 처방분에 이미 처리함 → 다시 안 함")
            else:
                store.mark_key(key, st["atc"], "stock_low", "fired", event["id"], st)
                followups.append({"id": f"{event['id']}>stock_low", "type": "stock_low", "at": event["at"],
                                  "item_seq": r["ref"], "atc": st["atc"], "stock": st})
                parts.append("→ stock_low 이벤트 발생")
    return GateResult("skip", "; ".join(parts), {"slot": slot, "recorded": recorded, "duplicate": dup,
                                                "not_due": not_due, "stock": stocks}, followups=followups)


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
