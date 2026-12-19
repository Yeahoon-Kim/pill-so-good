"""Turn a trace.jsonl (CLI replay or web live run) into what the screen shows: one step per event with the gate verdict,
the agent's tool calls, approvals, final action, evidence; plus a state view (timetable, stock, outputs).

No decisions are made here: everything comes from the trace and the state DB written by agent/run.py.
"""
from __future__ import annotations

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from .. import gate
from ..run import PRICE
from ..state import StateStore

TOOL_LABEL = {"update_schedule": "시간표 변경", "pause_supplement": "영양제 쉬기", "resume_supplement": "영양제 다시 먹기",
              "notify": "알림 보내기", "create_refill_reminder": "재처방 준비 알림", "add_supplement": "영양제 추가",
              "confirm_item": "제품 확인"}
TYPE_LABEL = {"prescription_added": "새 처방", "prescription_ended": "처방 종료", "dose_due": "복용 시각",
              "dose_taken": "먹었어", "stock_low": "재고 부족", "refill_registered": "진료 예약 등록",
              "user_decision": "승인/거절", "setup": "시작 상태", "profile": "설정 변경",
              "dose_untaken": "먹었어 취소", "stock_set": "남은 개수 고침", "revert": "되돌리기",
              "supplement_set": "영양제 직접 바꿈", "prescription_cancel": "처방 취소", "supplement_added": "영양제 추가",
              "wrong_item": "다른 제품이에요", "routine_check": "영양제 점검",
              "life_changed": "생활 시간 바꿈", "digest": "오늘의 요약"}
# What the assistant is doing, in plain Korean, per tool call (live progress bubble and the record-mode step list).
STEP_LABEL = {"review_prescription": "처방 읽고 약 찾기 · 영양제와 부딪히는지 점검", "review_event": "상황 점검",
              "review_supplement": "제품 찾기 · 성분·함량 합산 · 약과 부딪히는지 점검",
              "add_supplement": "영양제 추가 제안 작성", "confirm_item": "어느 제품인지 사용자에게 확인 요청",
              "review_stock": "남은 약·진료 예약 점검", "review_end": "끝난 처방 점검",
              "get_context": "지금 먹는 약·영양제 확인", "get_state": "지금 먹는 약·영양제 확인",
              "find_drug": "약 찾기", "check_conflicts": "영양제와 부딪히는지 점검",
              "timing_rules": "먹는 간격 규칙 확인", "was_notified": "전에 알린 적 있는지 확인",
              "draft_schedule": "시간표 수정안 만들기", "draft_restore": "원래 시간표로 돌릴 안 만들기",
              "stock_status": "남은 약 개수 확인", "record_prescription": "처방 기록",
              "conclude": "판단 정리", "update_schedule": "시간표 변경 제안 작성", "pause_supplement": "영양제 쉬기 제안 작성",
              "resume_supplement": "영양제 다시 먹기 제안 작성", "notify": "알림 문구 작성",
              "create_refill_reminder": "재처방 준비 알림 작성", "write_todos": "할 일 정리", "task": "도우미에게 맡김"}
STEP_PREFIX = [("review_", "점검"), ("draft_", "안 만들기"), ("get_", "확인"), ("check_", "점검"), ("find_", "찾기")]


def step_label(name: str) -> str:
    if name in STEP_LABEL:
        return STEP_LABEL[name]
    for pre, word in STEP_PREFIX:       # new tool names still read sensibly
        if name.startswith(pre):
            return f"{word} ({name[len(pre):]})"
    return f"확인 작업 ({name})"


def plain_steps(names: list[str]) -> list[str]:
    """Tool names in call order → plain-language steps, consecutive repeats merged."""
    out: list[str] = []
    for n in names:
        lab = step_label(n)
        if not out or out[-1] != lab:
            out.append(lab)
    return out


LEVEL_LABEL = {"include_info": "안내까지", "warning_only": "경고만"}
SOURCE_RE = re.compile(r'"source": \{"id": "([^"]+)", "title": "([^"]*)", "publisher": "([^"]*)"')
ITEM_RE = re.compile(r'"level": "(\w+)", (?:"kind": "[^"]*", "certainty": "[^"]*", )?"ingredient": (?:"([^"]*)"|null), '
                     r'"title": "([^"]*)", "text": "([^"]*)"')
SOURCE2_RE = re.compile(r'"source": "([^"]+)"(?:, "source_title": "([^"]*))?')


def _json(text: str):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def digest_label(d: dict) -> str:
    return f"요약 받기 → 켬 {d.get('at')}" if d.get("on") else "요약 받기 → 끔"


def read_trace(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# --- steps ------------------------------------------------------------------------------------------------------

def build_steps(records: list[dict]) -> list[dict]:
    steps: list[dict] = []
    by_key: dict[tuple, dict] = {}

    def new(kind: str, track: str, sid: str, idx: int, **kw) -> dict:
        st = {"key": f"{track}/{sid}", "track": track, "id": sid, "type": kind, "type_label": TYPE_LABEL.get(kind, kind),
              "at": None, "text": "", "event": None, "gate": None, "tools": [], "interrupts": [], "decisions": [],
              "agent_text": None, "final": None, "first": idx, "last": idx, **kw}
        steps.append(st)
        by_key[(track, sid)] = st
        return st

    for i, r in enumerate(records):
        t, track = r["type"], r.get("track", "")
        if t == "setup":
            new("setup", track, f"setup-{i}", i, text="; ".join(p.get("text", "") for p in r.get("prescriptions", [])))
            continue
        if t == "profile":
            bits = ([f"알림 수준 → {LEVEL_LABEL.get(r.get('notify_level'), r.get('notify_level'))}"] if r.get("notify_level") else []) \
                + ([digest_label(r["digest"])] if r.get("digest") else [])
            new("profile", track, r.get("event_id") or f"profile-{i}", i, text=" · ".join(bits)
                + (f" — {r['note']}" if r.get("note") else ""), at=r.get("at"))
            continue
        if t == "digest":            # the rule gate sent the queued info messages as one message (agent/digest.py)
            new("digest", track, r["id"], i, text=r["message"], at=r["at"], digest={k: r.get(k) for k in ("count", "lines", "message")},
                gate={"route": "skip", "reason": r.get("reason"), "detail": {}, "action": "notify"})
            continue
        if t == "event":
            ev = r["event"]
            st = new(ev["type"], track, ev["id"], i, event=ev, at=(ev.get("at") or "")[:16] or None)
            st["text"] = ev.get("text") or ev.get("note") or _event_text(ev)
            if ev["type"] == "routine_check":
                st["type_label"] = "시작 점검" if ev.get("reason") == "start" else "재점검"
                st["text"] = _event_text(ev)
            continue
        st = by_key.get((track, r.get("event_id")))
        if st is None:
            continue
        st["last"] = i
        if t == "gate":
            st["gate"] = {k: r.get(k) for k in ("route", "reason", "detail", "action")}
        elif t == "tool_call":
            st["tools"].append({"name": r["name"], "args": r.get("args", {}), "result": None})
        elif t == "tool_result":
            call = next((c for c in st["tools"] if c["name"] == r["name"] and c["result"] is None), None)
            if call is None:
                call = {"name": r["name"], "args": {}, "result": None}
                st["tools"].append(call)
            call["result"] = r.get("content", "")
        elif t == "interrupt":
            st.setdefault("pivot", i)
            st["interrupts"].append({"actions": r["actions"], "policy": r.get("policy") or [None] * len(r["actions"])})
        elif t == "decision":
            d = {k: r.get(k) for k in ("tool", "args", "decision", "message", "by", "decided_by_event", "choice")}
            st["decisions"].append(d)
            by = by_key.get((track, r.get("decided_by_event")))
            if by is not None and by is not st:
                by["decisions"].append({**d, "origin": st["id"]})
                by["last"] = max(by["last"], i)
        elif t == "digest_queued":           # an approved info message waits for the digest instead of going out
            st.setdefault("deferred", []).append({k: r.get(k) for k in ("at", "due", "text", "note")})
        elif t == "agent_text":
            st["agent_text"] = r.get("text")
        elif t == "recheck":                 # a change was re-checked and nothing new appeared (no follow-up event)
            st["recheck"] = r.get("reason")
        elif t == "final":
            st["final"] = {k: r.get(k) for k in ("action", "attempted", "conclusion", "tokens", "policy_rejects")}
    for st in steps:
        _label(st)
    return steps


def _event_text(ev: dict) -> str:
    if ev["type"] == "dose_taken":
        return "먹었어" + (f" ({', '.join(ev.get('items', []))})" if ev.get("items") else "") + \
            (f" — {ev['slot'][11:16]} 회차" if ev.get("slot") else "")
    if ev["type"] == "dose_due":
        return f"{(ev.get('at') or '')[11:16]} 복용 시각"
    if ev["type"] == "user_decision":
        return ", ".join(f"{TOOL_LABEL.get(k, k) if k != '*' else '나머지'}: {'승인' if v == 'approve' else '거절'}"
                         for k, v in ev.get("decisions", {}).items())
    if ev["type"] == "refill_registered":
        return f"{ev.get('date', '')} {ev.get('note', '')}".strip()
    if ev["type"] == "prescription_ended":
        return f"처방 종료 ({ev.get('atc') or ev.get('item_seq')})"
    if ev["type"] == "dose_untaken":
        return "먹었어 취소" + (f" ({', '.join(ev.get('items', []))})" if ev.get("items") else "") + \
            (f" — {ev['slot'][5:16].replace('T', ' ')} 회차" if ev.get("slot") else "")
    if ev["type"] == "stock_set":
        return f"남은 개수 직접 셈: {ev.get('count')}개"
    if ev["type"] == "revert":
        return f"되돌리기: {ev.get('target', '')}"
    if ev["type"] == "prescription_cancel":
        return f"처방 취소: {ev.get('target') or ev.get('item_seq') or ev.get('drug') or ''}"
    if ev["type"] == "supplement_set":
        bits = ([("다시 먹기" if ev["active"] else "쉬기")] if ev.get("active") is not None else []) + \
               ([f"시간 {ev['time'] if isinstance(ev['time'], str) else ', '.join(ev['time'])}"] if ev.get("time") else [])
        return f"영양제 {ev.get('supplement', '')}: {', '.join(bits)}"
    if ev["type"] == "life_changed":
        from ..gate import LIFE_KO
        return "생활 시간 바꿈: " + " · ".join(f"{LIFE_KO.get(k, k)} {v}" for k, v in (ev.get("life") or {}).items())
    if ev["type"] == "supplement_added":
        return ev.get("text") or f"신고번호 {ev.get('report_no', '')}"
    if ev["type"] == "routine_check":
        return ("등록된 영양제를 한 번 점검 (영양제끼리 간격·합계와 상한)" if ev.get("reason") == "start" else
                f"{ev.get('cause', '')}에서 생활 시간이 바뀌어 약 시각이 옮겨짐 → 다시 점검" if ev.get("cause_type") == "life_changed" else
                f"{ev.get('cause', '')}에서 먹는 영양제·시각이 바뀜 → 다시 점검")
    if ev["type"] == "stock_low":
        s = ev.get("stock") or {}
        return f"{s.get('name', '')} 남은 {s.get('remaining')}개" if s else ""
    return ""


def _label(st: dict) -> None:
    """Timeline mark: 행동 / 제안(승인 대기·승인·거절) / 침묵 / 건너뜀, plus the reason shown in the middle."""
    g, f = st["gate"] or {}, st["final"]
    st["decider"] = "규칙 관문 (LLM 없음)" if g.get("route") == "skip" else "Deep Agents" if g.get("route") == "agent" else "-"
    if st["type"] == "digest":
        st["mark"], st["mark_class"], st["reason"] = "요약", "digest", (g.get("reason") or "")
        return
    if st["type"] in ("setup", "profile"):
        st["mark"], st["mark_class"], st["reason"] = "설정", "info", st["text"]
        return
    if st["type"] == "user_decision":
        st["decider"] = "사람 (승인/거절)"
        ds = [d for d in st["decisions"] if d["by"] == "user"]
        if not ds:
            st["mark"], st["mark_class"], st["reason"] = "없음", "muted", "승인할 제안 없음"
        else:
            rej = [d for d in ds if d["decision"] == "reject"]
            st["mark"] = "거절" if len(rej) == len(ds) else "일부 거절" if rej else "승인"
            st["mark_class"] = "reject" if rej else "approve"
            st["reason"] = "; ".join(f"{TOOL_LABEL.get(d['tool'], d['tool'])} {'승인' if d['decision'] == 'approve' else '거절'}"
                                     for d in ds) + (f" — \"{rej[0]['message']}\"" if rej and rej[0].get("message") else "")
        if st.get("recheck"):
            st["reason"] += f" / {st['recheck']}"
        return
    undo = (g.get("detail") or {}).get("undo")
    if g.get("route") == "skip" and undo is not None:
        st["undo"] = undo
        if undo.get("changed"):
            st["mark"] = "고침" if st["type"] in gate.UNDO_FIX else "되돌림"
            st["mark_class"] = "undo"
        else:
            st["mark"], st["mark_class"] = "건너뜀", "skip"
        st["reason"] = g.get("reason") or ""
        return
    if g.get("route") == "skip":
        if g.get("action") == "notify":
            st["mark"], st["mark_class"] = "행동", "act"
        else:
            st["mark"], st["mark_class"] = "건너뜀", "skip"
        st["reason"] = g.get("reason") or ""
        return
    asked = [a for it in st["interrupts"] for a, p in zip(it["actions"], it["policy"]) if not p
             and a["name"] != "confirm_item"]
    confirm = [a for it in st["interrupts"] for a, p in zip(it["actions"], it["policy"]) if not p
               and a["name"] == "confirm_item"]
    blocked = [(a, p) for it in st["interrupts"] for a, p in zip(it["actions"], it["policy"]) if p]
    concl = (f or {}).get("conclusion") or {}
    called = next((c["args"] for c in reversed(st["tools"]) if c["name"] == "conclude"), {})
    st["reason"] = concl.get("reason") or called.get("reason") or g.get("reason") or ""
    st["blocked"] = [{"tool": a["name"], "why": p} for a, p in blocked]
    picked = [d for d in st["decisions"] if d["tool"] == "confirm_item" and "origin" not in d]
    if not asked:
        if confirm and f is None and not picked:
            st["mark"], st["mark_class"] = "제품 확인 대기", "pending"
        else:
            st["mark"], st["mark_class"] = ("침묵", "silent") if f else ("판단 중", "muted")
        return
    user = [d for d in st["decisions"] if d["by"] in ("user", "system") and d["tool"] != "confirm_item"]
    if f is None or len(user) < len(asked):
        st["mark"], st["mark_class"] = "제안 · 승인 대기", "pending"
        return
    rej = [d for d in user if d["decision"] == "reject"]
    if not rej:
        st["mark"], st["mark_class"] = "제안 · 승인", "approve"
    elif len(rej) == len(user):
        st["mark"], st["mark_class"] = "제안 · 거절", "reject"
    else:
        st["mark"], st["mark_class"] = "제안 · 일부 거절", "reject"


# --- details for the middle panel ------------------------------------------------------------------------------

def _engine_items(drug: str, data: dict) -> list[dict]:
    """check_conflicts result, or review_prescription's `conflicts` (items carry source id + source_title)."""
    if not data.get("items"):
        return [{"kind": "engine", "level": "none", "title": f"{drug}: 이 약과 직접 관련된 주의 없음",
                 "text": data.get("note", ""), "sources": []}]
    out = []
    for it in data["items"]:
        s = it.get("source")
        if isinstance(s, str):
            s = {"id": s, "title": it.get("source_title") or "", "publisher": ""}
        out.append({"kind": "engine", "level": it["level"], "title": it["title"], "text": it["text"],
                    "advice": it.get("advice"), "sources": [s] if s else []})
    return out


def _stock_ev(d: dict) -> dict:
    return {"kind": "stock", "level": "info", "title": f"남은 개수: {_stock_text(d)}",
            "text": "; ".join(f"이미 등록됨: {r.get('kind')} {r.get('date') or ''} {r.get('note') or ''}"
                              for r in d.get("refills_registered", [])) or "등록된 재처방 없음", "sources": []}


def _restore_ev(d: dict) -> dict | None:
    if not d or d.get("error"):
        return None
    ch = d.get("changes") or []
    paused = ", ".join(p.get("name", "") for p in d.get("paused_by_this_prescription") or [])
    return {"kind": "restore", "level": "info",
            "title": "처방 전 시간표로 되돌릴 안: " + ("; ".join(f"{c.get('name')} {', '.join(c.get('from') or []) or '-'} → "
                                                     f"{', '.join(c.get('to') or []) or '-'}" for c in ch) or "바꿀 것 없음"),
            "text": f"이 처방 때문에 쉬던 영양제: {paused}" if paused else "", "sources": []}


def _amount(v, unit: str) -> str:
    return f"{v:g} {unit}" if isinstance(v, (int, float)) else "-"


def supplement_review(st: dict) -> dict | None:
    """The last found review_supplement result of a step (None if it never found a product)."""
    for c in reversed(st["tools"]):
        if c["name"] == "review_supplement":
            d = _json(c.get("result") or "")
            if d and d.get("status") == "found":
                return d
    return None


def confirmed_item(st: dict) -> dict | None:
    """The DB record the step settled on (review_prescription / review_supplement `confirmed_item`), for the line
    '확인한 제품: …' and the '다른 제품이에요' control. how: exact (matched the input) | user (the person picked it)."""
    for c in reversed(st["tools"]):
        if c["name"] in ("review_supplement", "review_prescription"):
            d = _json(c.get("result") or "")
            if d and d.get("confirmed_item"):
                it = d["confirmed_item"]
                med = "item_seq" in it
                ings = ([", ".join(it.get("ingredients") or [])] if med else
                        [f"{i['name']} {_amount(i['amount'], i['unit'])}" for i in it.get("ingredients") or []
                         if i.get("amount") is not None])
                return {"kind": "medicine" if med else "supplement", "how": it.get("how"), "name": it["name"],
                        "maker": it.get("company") if med else it.get("manufacturer"),
                        "id_label": "품목기준코드" if med else "신고번호",
                        "id": it.get("item_seq") if med else it.get("report_no"), "ingredients": [x for x in ings if x]}
    return None


def product_summary(st: dict) -> dict | None:
    """For the phone feed: the product the assistant recognised, its daily amounts and the overlapping totals."""
    d = supplement_review(st)
    if not d:
        return None
    over = [t for t in d.get("totals", []) if t["overlap"] or (t.get("limit") or {}).get("status") not in (None, "within")]
    return {"name": d["product"]["name"], "category": d["product"].get("category"),
            "ingredients": [f"{i['name']} {_amount(i['amount'], i['unit'])}" for i in d.get("ingredients", [])],
            "overlap": [f"{t['name']} 합계 {_amount(t['total'], t['unit'])}"
                        + (f" (상한의 {t['limit']['percent']:g}%)" if t.get("limit") else "") for t in over],
            "over_limit": d.get("over_limit", []),
            "warning": bool((d.get("conflicts") or {}).get("consult_warning")),
            "times": [f"{t['time']} {t['label']}" for t in (d.get("draft") or {}).get("times", [])]}


def _supplement_ev(d: dict) -> list[dict]:
    """Evidence of a review_supplement result: the product with its ingredients table, the engine's conflicts with the
    person's drugs (source ids), and the slot it would go in with the reasons."""
    p = d["product"]
    rows = []
    tot = {t["ingredient"]: t for t in d.get("totals", [])}
    for i in d.get("ingredients", []):
        t = tot.get(i["ingredient"]) or {}
        lim = t.get("limit") or {}
        rows.append({"name": i["name"], "amount": _amount(i["amount"], i["unit"]),
                     "total": _amount(t.get("total"), t.get("unit", "")) if t else "-",
                     "with": [x["name"] for x in t.get("products", []) if x["name"] != p["name"]],
                     "limit": f"{lim['percent']:g}%" if lim else "상한 없음", "status": lim.get("status")})
    product = {"kind": "product", "level": "warn" if d.get("over_limit") else "info",
               "title": f"확인한 제품: {p['name']}" + (f" ({p['manufacturer']})" if p.get("manufacturer") else ""),
               "text": f"신고번호 {p['report_no']} · "
                       + {"exact": "목록과 정확히 일치 · ", "user": "사용자가 후보에서 고름 · "}.get(
                           (d.get("confirmed_item") or {}).get("how"), "")
                       + f"라벨 섭취방법: {p.get('label_directions') or '-'}",
               "rows": rows, "sources": [{"id": "MFDS_I0030", "title": "건강기능식품 품목제조 신고사항", "publisher": "식품의약품안전처"}]
               + ([{"id": "KDRI2025", "title": "2025 한국인 영양소 섭취기준 (상한)", "publisher": ""}] if any(r["status"] for r in rows) else [])}
    conf = d.get("conflicts") or {}
    items = []
    for it in conf.get("items", []):
        srcs = [{"id": it["source"], "title": it.get("source_title") or "", "publisher": ""}] if it.get("source") else []
        srcs += [{"id": x, "title": "", "publisher": ""} for x in it.get("also_sources") or []]
        items.append({"kind": "engine", "level": it["level"], "title": f"{it['drug']} · {it['title']}", "text": it["text"],
                      "advice": it.get("advice"), "sources": srcs})
    if not items:
        items = [{"kind": "engine", "level": "none", "title": "지금 먹는 약과 직접 관련된 주의 없음",
                  "text": conf.get("note", ""), "sources": []}]
    dr = d.get("draft") or {}
    slot = {"kind": "slot", "level": "info",
            "title": "넣을 시각: " + (", ".join(f"{t['time']} {t['label']}" for t in dr.get("times", [])) or "-"),
            "text": " · ".join(dr.get("spacing_rules", []) + dr.get("why", []) + dr.get("violations", [])), "sources": []}
    # Core #238/#239: plain info lines (what may happen above an upper limit, foreign assessments of a functional amount)
    info = [{"kind": "engine", "level": "info", "title": f"참고 · {t['name']} 상한 초과 시",
             "text": t["over_effect"]["text"], "sources": [{"id": t["over_effect"]["source"], "title": "", "publisher": ""}]}
            for t in d.get("totals", []) if t.get("over_effect")]
    info += [{"kind": "engine", "level": "info", "title": f"참고 · {n['title']}",
              "text": " ".join([n["text"]] + [x["text"] for x in n.get("details", [])]),
              "sources": [{"id": x, "title": "", "publisher": ""}
                          for x in dict.fromkeys([n["source"]] + [x["source"] for x in n.get("details", [])])]}
             for n in d.get("functional_notes", [])]
    return [product] + info + (items + [slot] if conf.get("consult_warning") else [slot] + items)


def evidence(st: dict) -> list[dict]:
    """Engine findings with source ids/titles (check_conflicts / review_prescription), stock numbers (stock_status /
    review_event), restore plan (draft_restore / review_event)."""
    out = []
    for c in st["tools"]:
        res = c.get("result") or ""
        if c["name"] in ("check_conflicts", "review_prescription"):
            data = _json(res)
            if data and c["name"] == "review_prescription":
                if data.get("conflicts") is not None:
                    out += _engine_items((data.get("drug") or {}).get("name", ""), data["conflicts"])
            elif data and "items" in data:
                out += _engine_items(data.get("drug", {}).get("name", ""), data)
            elif not data:      # result cut in the trace: read what is there
                srcs = [{"id": a, "title": b, "publisher": c_} for a, b, c_ in SOURCE_RE.findall(res)]
                srcs = srcs or [{"id": a, "title": b, "publisher": ""} for a, b in SOURCE2_RE.findall(res)]
                for n, (lvl, _ing, title, text) in enumerate(ITEM_RE.findall(res)):
                    out.append({"kind": "engine", "level": lvl, "title": title, "text": text,
                                "sources": srcs[n:n + 1]})
        elif c["name"] == "review_supplement":
            data = _json(res)
            if data and data.get("status") == "found":
                out = [e for e in out if e["kind"] not in ("product", "slot")] + _supplement_ev(data)
        elif c["name"] in ("stock_status", "review_event", "review_stock"):
            d = _json(res) or {}
            if c["name"] != "stock_status":
                d = d.get("stock") or {}
            if d.get("status"):
                out.append(_stock_ev(d))
        if c["name"] in ("draft_restore", "review_event", "review_end"):
            d = _json(res) or {}
            ev = _restore_ev(d if c["name"] == "draft_restore" else d.get("restore") or {})
            if ev:
                out.append(ev)
    it = confirmed_item(st)
    if it and it["kind"] == "medicine":            # a supplement's record is the product table below
        src = ({"id": "MFDS_DRUG", "title": "의약품 제품 허가정보", "publisher": "식품의약품안전처"} if it["kind"] == "medicine"
               else {"id": "MFDS_I0030", "title": "건강기능식품 품목제조 신고사항", "publisher": "식품의약품안전처"})
        out.insert(0, {"kind": "item", "level": "info",
                       "title": f"확인한 {'약' if it['kind'] == 'medicine' else '제품'}: {it['name']}"
                                + (f" · {it['maker']}" if it.get("maker") else "") + f" · {it['id_label']} {it['id']}",
                       "text": ("목록과 정확히 일치" if it["how"] == "exact" else "사용자가 후보에서 고름")
                               + (" · 성분 " + ", ".join(it["ingredients"]) if it["ingredients"] else ""),
                       "sources": [src]})
    g = st["gate"] or {}
    if st.get("type") == "routine_check":
        out += check_evidence((g.get("detail") or {}))
    if g.get("route") == "skip" and g.get("detail"):
        d = g["detail"]
        for r in d.get("skipped", []):
            out.append({"kind": "gate", "level": "info", "title": f"건너뜀: {r['name']}", "text": r["reason"], "sources": []})
        for ref, s in (d.get("stock") or {}).items():
            out.append({"kind": "stock", "level": "info", "title": f"{s.get('name', ref)}: {_stock_text(s)}",
                        "text": s.get("note", ""), "sources": []})
    return out


def check_evidence(d: dict) -> list[dict]:
    """Start check / re-check: what the engine found new (spacing rule broken, over the limit, functional amount),
    each with its source id, and the schedule fix the gate drafted."""
    out = []
    for f in d.get("findings", []):
        if f["kind"] == "spacing":
            out.append({"kind": "engine", "level": "warn", "title": f"간격 규칙 · {f['title']}", "text": f["text"],
                        "sources": [{"id": f["source"], "title": "", "publisher": ""}]})
        else:
            srcs = [f["source"]] + ([f["limit"]["source"]] if f.get("limit") else [])
            out.append({"kind": "engine", "level": "info", "title": f"참고 · {f['title']}", "text": f["text"],
                        "sources": [{"id": x, "title": "", "publisher": ""} for x in dict.fromkeys(srcs)]})
    dr = d.get("draft") or {}
    if dr.get("changes"):
        out.append({"kind": "slot", "level": "info", "title": "시간표 수정안: " + "; ".join(
            f"{c.get('slot') or c['name']} {', '.join(c['from']) or '-'} → {', '.join(c['to'])}" for c in dr["changes"]),
            "text": " · ".join(w for c in dr["changes"] for w in c.get("why", [])), "sources": []})
    if not d.get("findings"):
        out.append({"kind": "engine", "level": "none", "title": "새로 알릴 간격·상한 문제 없음",
                    "text": f"점검한 항목 {d.get('checked', 0)}개는 이미 알렸거나 처음부터 있던 것", "sources": []})
    return out


def _stock_text(s: dict) -> str:
    if s.get("status") == "unknown":
        return "모름 (복용 기록이 빠진 회차가 있어 추정하지 않음)"
    return (f"{s.get('remaining'):g}개, {s.get('days_left'):g}일분 · {s.get('last_dose_on')}까지 먹을 수 있음 · "
            f"방문 권장 {s.get('visit_by')}") if s.get("remaining") is not None else "-"


def describe_action(action: dict, store: StateStore | None) -> dict:
    """An approval card line: what the tool would do, in words, with the schedule diff when there is one."""
    name, args = action["name"], action.get("args", {})
    card = {"tool": name, "label": TOOL_LABEL.get(name, name), "args": args, "lines": [], "changes": []}
    if name == "update_schedule":
        card["lines"].append(args.get("summary", ""))
        plan = store.draft(args.get("draft_id", "")) if store else None
        if plan:
            card["changes"] = [{"name": c.get("slot") or c["name"], "from": c["from"], "to": c["to"]}
                               for c in plan.get("changes", [])]
            card["notes"] = plan.get("card_notes") or []
    elif name in ("pause_supplement", "resume_supplement"):
        ident = args.get("supplement_id", args.get("supplement"))
        s = store.supplement(ident) if (store and ident not in (None, "")) else None
        who = f"{s['slot']} ({s['name']})" if s else str(ident)
        card["lines"].append(f"{who} " + ("쉬기" if name == "pause_supplement" else "다시 먹기"))
        if args.get("reason"):
            card["lines"].append(f"이유: {args['reason']}")
    elif name == "notify":
        card["lines"].append(f"[{'경고' if args.get('level') == 'warning' else '안내'}] {args.get('message', '')}")
        card["questions"] = args.get("questions") or []
    elif name == "add_supplement":
        plan = store.draft(args.get("draft_id", "")) if store else None
        card["lines"].append(args.get("summary", ""))
        if args.get("paused_reason"):
            card["lines"].append(f"쉬는 상태로 추가: {args['paused_reason']}")
        if plan:
            card["notes"] = plan.get("card_notes") or []      # info lines (over the limit, functional amount), not warnings
            card["product"], card["slot"] = plan.get("name"), plan.get("slot")
            card["report_no"] = plan.get("report_no")
            card["changes"] = [{"name": plan.get("slot") or plan.get("name"), "from": [],
                                "to": [t["time"] for t in plan.get("times", [])]}]
    elif name == "confirm_item":
        conf = action.get("confirm") or {}
        card["lines"].append(args.get("reason", ""))
        card.update(kind=conf.get("kind"), candidates=conf.get("candidates") or [], why=conf.get("why") or [],
                    mismatch=conf.get("mismatch") or [], total=conf.get("total"))
    elif name == "create_refill_reminder":
        card["lines"].append(f"{args.get('date', '')}까지 병원·약국 방문")
        card["lines"].append(args.get("note", ""))
    return card


def outputs(steps: list[dict]) -> dict:
    """Pharmacist questions and refill notes proposed so far, with what the person decided."""
    questions, refills, notices = [], [], []
    for st in steps:
        decided = {}
        for d in st["decisions"]:
            if "origin" not in d:
                decided.setdefault(d["tool"], d["decision"])
        for it in st["interrupts"]:
            for a, p in zip(it["actions"], it["policy"]):
                if a["name"] == "confirm_item":
                    continue
                status = "막힘(정책)" if p else {"approve": "승인", "reject": "거절"}.get(decided.get(a["name"]), "승인 대기")
                args = a.get("args", {})
                if a["name"] == "notify":
                    notices.append({"event": st["id"], "status": status, "level": args.get("level"),
                                    "message": args.get("message", "")})
                    for q in args.get("questions") or []:
                        questions.append({"event": st["id"], "status": status, "text": q})
                elif a["name"] == "create_refill_reminder":
                    refills.append({"event": st["id"], "status": status, "date": args.get("date"),
                                    "note": args.get("note", "")})
    return {"questions": questions, "refills": refills, "notices": notices}


def cost(tokens: dict) -> float:
    return tokens.get("input", 0) * PRICE["input"] + tokens.get("output", 0) * PRICE["output"]


# --- state panel ------------------------------------------------------------------------------------------------

def _safe(fn, default=None):
    """Older run DBs (before step 2) lack some tables/columns: show what is there."""
    try:
        return fn()
    except (sqlite3.Error, KeyError, TypeError, ValueError):
        return default


def state_view(store: StateStore, now: str | None) -> dict:
    now = (now or "")[:16]
    day = now[:10]
    sched = []
    for e in store.schedule():
        why = _safe(lambda: gate._not_due(e, store, day)) if day else None
        taken = _safe(lambda: store.intake_for(e["ref"], f"{day}T{e['time']}")) if day else None
        sched.append({**e, "off": why, "taken": bool(taken)})
    stock = []
    seen = set()
    for rx in store.prescriptions():
        if rx["item_seq"] in seen:
            continue
        seen.add(rx["item_seq"])
        s = _safe(lambda: store.stock(rx["item_seq"], now)) if now else None
        stock.append({"name": rx["name"], "item_seq": rx["item_seq"], "start": rx["start"], "end": rx["end"],
                      "status": (s or {}).get("status", "unknown"), "remaining": (s or {}).get("remaining"),
                      "days_left": (s or {}).get("days_left"), "runs_out_on": (s or {}).get("runs_out_on"),
                      "visit_by": (s or {}).get("visit_by"), "note": (s or {}).get("note", ""),
                      "adjusted": (s or {}).get("adjusted")})
    prof = store.profile()
    return {"at": now, "notify_level": prof.get("notify_level"), "life": prof.get("life"), "schedule": sched,
            "digest": _safe(store.digest, {"on": False, "at": "21:00"}),
            "digest_pending": len(_safe(store.digest_pending, [])),
            "supplements": [{k: s[k] for k in ("id", "report_no", "slot", "name", "active", "paused_reason", "servings")}
                            for s in store.supplements()],
            "stock": stock,
            "refills": _safe(lambda: [{k: r[k] for k in ("item_seq", "kind", "date", "note", "event_id")}
                                      for r in store.refills()], [])}


def reminder_intakes(steps: list[dict], stores: dict) -> None:
    """For each dose reminder, which reminded items have an intake for that slot (st['intake'] = {ref: {taken_at,
    event_id}}): from the state DB when there is one (live: the current store), else from the trace's '먹었어' steps."""
    from_trace: dict[tuple, dict] = {}
    for st in steps:
        d = (st.get("gate") or {}).get("detail") or {}
        if st["type"] == "dose_taken":
            for r in d.get("recorded", []):
                from_trace[(st["track"], r["ref"], d.get("slot"))] = {"taken_at": st["at"], "event_id": st["id"]}
        elif st["type"] == "dose_untaken":
            for r in d.get("removed", []):
                from_trace.pop((st["track"], r["ref"], r["slot_time"]), None)
    for st in steps:
        d = (st.get("gate") or {}).get("detail") or {}
        if st["type"] != "dose_due" or not d.get("reminded"):
            continue
        store, slot, got = stores.get(st["track"]), d.get("slot"), {}
        for r in d["reminded"]:
            rec = _safe(lambda: store.intake_for(r["ref"], slot), False) if store is not None else False
            if rec is False:            # no DB (or an old schema): what the trace says
                hit = from_trace.get((st["track"], r["ref"], slot))
            else:
                hit = rec and {"taken_at": rec["taken_at"][:16], "event_id": rec["event_id"]}
            if hit:
                got[r["ref"]] = hit
        st["intake"] = got


def step_states(steps: list[dict], snapshots: list[dict]) -> dict:
    """For each step, the state captured right after the action that handled it (snapshots: {'n': records, 'state'})."""
    out = {}
    for st in steps:
        at = st.get("pivot", st["last"])
        snap = next((s for s in snapshots if s["n"] > at and s.get("track", st["track"]) == st["track"]), None)
        if snap:
            out[st["key"]] = snap["state"]
    return out


# --- nutrient bars ("영양제로 채우는 하루 영양") -------------------------------------------------------------------

BARS = 4


@lru_cache(maxsize=512)
def _intake(products: tuple[tuple[str, float], ...], age: int, sex: str) -> dict:
    from ..engine.intake import check_intake
    from ..engine.profile import Profile
    from ..tools import open_kb
    kb = open_kb()
    try:
        return check_intake(kb, Profile(age=age, sex=sex), list(products))
    finally:
        kb.close()


def nutrition(before: list[tuple[str, float]], now: list[tuple[str, float]], age: int, sex: str) -> dict | None:
    """Daily amounts from supplements only, as bars: the bar's end = the upper limit, the tick = the recommended intake
    (as a % of the bar), `before` = the part already taken before this step. The nutrients this step raises come first,
    then those nearest their limit. None when nothing can be drawn."""
    cur = _intake(tuple(sorted(now)), age, sex)
    was = {e["ingredient"]: e["limit"]["percent"] for e in _intake(tuple(sorted(before)), age, sex)["ingredients"] if e["limit"]}
    refs = [e for e in cur["ingredients"] if (e["reference"] or {}).get("percent")]
    rows = []
    for e in refs:
        lim = e["limit"]
        if not lim:
            continue
        pct, old = lim["percent"], min(was.get(e["ingredient"], 0.0), lim["percent"])
        rows.append({"name": e["name"], "total": e["total"], "limit": lim["value"], "unit": e["unit"], "percent": pct,
                     "before": old, "tick": round(pct / e["reference"]["percent"] * 100, 1),
                     "kind": e["reference"]["kind_ko"], "over": lim["status"] == "over"})
    if not rows:
        return None
    rows.sort(key=lambda r: (r["percent"] - r["before"] < 0.05, -r["percent"]))
    return {"rows": rows[:BARS], "more": max(0, len(rows) - BARS), "of": len(refs),
            "met": sum(e["reference"]["percent"] >= 100 for e in refs),
            "added": any(r["percent"] - r["before"] >= 0.05 for r in rows[:BARS]),
            "partial": bool(cur["unknown_products"] or cur["unread"] or cur["skipped"])}


def add_nutrition(steps: list[dict], states: dict, stores: dict[str, StateStore | None]) -> None:
    """st["nutrition"] for every step with a known state: what she takes then (paused ones left out), plus the product
    an add card proposes to start now (not one added paused, not a rejected one)."""
    last: dict[str, list] = {}
    for st in steps:
        state, store = states.get(st["key"]), stores.get(st["track"])
        if not state or state.get("final_only") or store is None:
            continue
        now = [(s["report_no"], float(s.get("servings") or 1)) for s in state["supplements"] if s["active"]]
        before, when = last.get(st["track"], now), ""
        last[st["track"]] = now
        have = {s["report_no"] for s in state["supplements"]}
        new = [a["report_no"] for c in st["cards"] for a in c["actions"]
               if a["tool"] == "add_supplement" and a.get("report_no") and not a["args"].get("paused_reason")]
        new = [n for n in dict.fromkeys(new) if n not in have]
        if new and st["mark_class"] in ("pending", "approve"):
            before, now = now, now + [(n, 1.0) for n in new]
            when = "승인하면 이렇게" if st["mark_class"] == "pending" else "승인한 뒤"
        if not now:
            continue
        p = _safe(store.profile, {}) or {}
        out = _safe(lambda: nutrition(before, now, int(p.get("age", 55)), p.get("sex", "F")))
        if out:
            st["nutrition"] = {**out, "when": when}
