"""Rule gate: runs before the LLM. Events whose answer is always the same end here, silent, with the reason logged.

Step 1 rule (S7): a prescription text naming a drug that was already checked and handled for the *current*
supplement set (same `notified` key: ATC × supplement-set hash) → keep the schedule, no new notification, no LLM call.
The refill is still recorded so later steps (stock, end date) see it.

S6 (no drug-specific conflict) is NOT decided here: recognising the drug in free text and checking it is the agent's
job. The runner's policy check makes sure the agent cannot act on it without a specific conflict.

Steps 2 and 3 add rules for `dose_due` / `dose_taken` (same answer every time) in `decide()`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .state import StateStore


@dataclass
class GateResult:
    route: str                       # "agent" | "skip"
    reason: str
    detail: dict = field(default_factory=dict)


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def decide(event: dict, store: StateStore) -> GateResult:
    kind = event["type"]
    if kind == "prescription_added":
        return _prescription(event, store)
    if kind in ("dose_due", "dose_taken", "prescription_ended", "stock_low"):
        return GateResult("skip", f"{kind}: 1단계 범위 밖(②③단계에서 구현)", {})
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
