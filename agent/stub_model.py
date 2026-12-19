"""Offline chat model with fixed rules, so the whole Deep Agent loop (tools → interrupt → approve/reject → state) runs
without an API key. It reads the prescription with regexes and follows the system prompt's decision rules literally.

It is the plumbing test double and also a baseline: "engine result + fixed rules, no language understanding".
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

DRUG_RE = re.compile(r"([가-힣A-Za-z]+(?:정|캡슐)[0-9.]*\s*(?:mg|밀리그램|밀리그람)?)")
DATE_RE = re.compile(r"(20\d\d)[-./](\d{1,2})[-./](\d{1,2})")


def parse_prescription(text: str) -> dict:
    drug = DRUG_RE.search(text)
    relation = "식전" if ("식전" in text or "공복" in text) else "식후" if "식후" in text else ""
    slots = [f"{m} {relation}".strip() for m in ("아침", "점심", "저녁") if m in text]
    times = re.search(r"1\s*일\s*(\d)\s*회", text)
    if "취침" in text or "자기 전" in text:            # bedtime dose: its own slot, after any named meal
        slots.append("취침 전")
    elif not slots and times and int(times[1]) in (2, 3):   # '1일 3회 식후' names no meal: spread over the meals
        slots = [f"{m} {relation}".strip() for m in (("아침", "저녁") if times[1] == "2" else ("아침", "점심", "저녁"))]
    slots = slots or ["아침 식후"]
    days = re.search(r"(\d+)\s*일\s*분", text)
    date = DATE_RE.search(text)
    return {"drug": drug[1].replace(" ", "") if drug else text.split()[0], "slots": slots,
            "days": int(days[1]) if days else 1,
            "start": f"{date[1]}-{int(date[2]):02d}-{int(date[3]):02d}" if date else ""}


class RuleBasedChatModel(BaseChatModel):
    model_name: str = "rule-stub"

    @property
    def _llm_type(self) -> str:
        return "rule-stub"

    def bind_tools(self, tools: Any, **kwargs: Any):  # tools are known by name; nothing to bind
        return self

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        msg = self._next(messages)
        msg.usage_metadata = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        return ChatResult(generations=[ChatGeneration(message=msg)])

    # --- policy ----------------------------------------------------------------------------------------------
    @staticmethod
    def _call(tool_name: str, **args) -> dict:
        return {"name": tool_name, "args": args, "id": "call_" + uuid.uuid4().hex[:10], "type": "tool_call"}

    def _next(self, messages: list[BaseMessage]) -> AIMessage:
        start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        event_text = str(messages[start].content)
        results: dict[str, Any] = {}
        for m in messages[start:]:
            if isinstance(m, ToolMessage):
                try:
                    results[m.name] = json.loads(m.content) if isinstance(m.content, str) else m.content
                except (json.JSONDecodeError, TypeError):
                    results[m.name] = m.content
        if "conclude" in results:
            return AIMessage(content="처리 끝.")
        self._unbundle(results)
        if "(stock_low)" in event_text:
            if "review_event" not in results:
                return AIMessage(content="", tool_calls=[self._call("review_event")])
            return self._stock_low(results)
        if "(prescription_ended)" in event_text:
            if "review_event" not in results:
                return AIMessage(content="", tool_calls=[self._call("review_event")])
            return self._ended(results)
        if "(routine_check)" in event_text:
            if "review_event" not in results:
                return AIMessage(content="", tool_calls=[self._call("review_event")])
            return self._routine(results)
        if "(supplement_added)" in event_text:
            return self._supplement(event_text, results)
        rx = parse_prescription(event_text.split("처방 문자", 1)[-1].split(":", 1)[-1])
        review = results.get("review_prescription")
        args = dict(drug_text=rx["drug"], slots=rx["slots"], days=rx["days"], start=rx["start"])
        if review is None:
            return AIMessage(content="", tool_calls=[self._call("review_prescription", **args)])
        if review.get("status") == "needs_confirmation":      # never pick: the person does (confirm_item)
            return self._confirm(results, "item_seq", lambda seq: self._call("review_prescription", **args, item_seq=seq))
        if review.get("status") != "recorded":
            return AIMessage(content="", tool_calls=[self._call("conclude", action="silent", reason="약을 찾지 못해 판단 보류")])
        drug = review["drug"]
        check = results["check_conflicts"]
        if not check.get("has_specific"):
            return AIMessage(content="", tool_calls=[self._call(
                "conclude", action="silent", reason=f"{drug['name']}: 이 약과 직접 관련된 영양제 주의 없음(일반 문구 제외)")])
        summary = check["summary"]
        spacing = [g for g in summary if g["resolution"] == "spacing"]
        consult = [g for g in summary if g["resolution"] == "consult" and g["level"] in ("warn", "critical")]
        if spacing and "draft_schedule" not in results:
            return AIMessage(content="", tool_calls=[self._call("draft_schedule")])
        writes = {"update_schedule", "pause_supplement", "notify"}
        if not writes & results.keys():
            level = (results.get("get_state") or {}).get("profile", {}).get("notify_level", "include_info")
            calls, lines = [], []
            draft = results.get("draft_schedule") or {}
            if draft.get("changes"):
                change_text = "; ".join(f"{c['name']} {','.join(c['from']) or '-'} → {','.join(c['to'])}"
                                        for c in draft["changes"])
                calls.append(self._call("update_schedule", draft_id=draft["draft_id"], summary=change_text))
                lines.append("시간표 수정안: " + change_text)
            paused = set()
            for g in consult:
                for sid in g["supplement_ids"]:
                    paused.add(sid)
                    calls.append(self._call("pause_supplement", supplement_id=sid,
                                            reason=f"{drug['name']}와 {g['ingredient']}: 상담 전까지 함께 먹지 않기를 권함"))
            for c in draft.get("cannot_fix", []):
                if c["supplement_id"] not in paused and "쉬기" in c["suggestion"]:
                    paused.add(c["supplement_id"])
                    calls.append(self._call("pause_supplement", supplement_id=c["supplement_id"],
                                            reason=f"{c['text']}: 처방 끝({c['prescription_end']})까지 쉬기"))
            questions = [f"{g['ingredient']} 제품을 {drug['name']}와 함께 먹어도 되나요? ({', '.join(g['sources'])})"
                         for g in consult]
            questions += [f"{g['ingredient']}의 간격 {g['spacing_hours']}시간이 맞나요? ({', '.join(g['sources'])})"
                          for g in spacing if g["needs_consult"]]
            dups = [f"{it['text']}. {it['advice']}." for it in check.get("items", [])
                    if str(it.get("title", "")).startswith(("같은 성분 중복", "병용금기"))]
            if dups:
                questions = [q for q in questions if not q.startswith(("같은 성분", "병용금기"))] + [
                    f"{drug['name']}를 기존 약과 함께 먹어도 되나요, 하나만 먹어야 하나요?"]
            if consult:
                calls.append(self._call("notify", message=" ".join(dups) if dups and len(dups) == len(consult) else
                                        "상담 전까지 함께 먹지 않기를 권함. " + " ".join(dups + lines),
                                        level="warning", questions=questions))
            elif level == "include_info" and calls:
                calls.append(self._call("notify", message=" ".join(lines), level="info", questions=questions))
            if calls:
                return AIMessage(content="", tool_calls=calls)
        done = [n for n in ("update_schedule", "pause_supplement", "notify") if n in results]
        action = "propose" if {"update_schedule", "pause_supplement"} & set(done) else "notify" if done else "silent"
        return AIMessage(content="", tool_calls=[self._call("conclude", action=action, reason=f"{drug['name']}: {', '.join(done) or '변경 필요 없음'}")])


    def _confirm(self, results: dict, key: str, again) -> AIMessage:
        done = results.get("confirm_item")
        review = results.get("review_prescription" if key == "item_seq" else "review_supplement") or {}
        if done is None:
            return AIMessage(content="", tool_calls=[self._call(
                "confirm_item", reason="; ".join(review.get("why") or []) or "목록에서 하나로 정해지지 않음")])
        if isinstance(done, dict) and done.get("confirmed"):
            return AIMessage(content="", tool_calls=[again(done["confirmed"][key])])
        return AIMessage(content="", tool_calls=[self._call(
            "conclude", action="silent", reason="목록에서 확인하지 못한 제품이라 판단하지 않음")])

    @staticmethod
    def _unbundle(results: dict) -> None:
        """Bundled read results under the single tools' names, so the rules below read them the same way."""
        review = results.get("review_prescription")
        if review and review.get("status") == "recorded":
            results["check_conflicts"] = review["conflicts"]
            if review.get("draft"):
                results["draft_schedule"] = review["draft"]
        ev = results.get("review_event")
        if ev:
            if "stock" in ev:
                results["stock_status"] = ev["stock"]
            if "restore" in ev:
                results["draft_restore"] = ev["restore"]
        for r in (review, ev):
            if r and r.get("state"):
                results["get_state"] = {"profile": {"notify_level": r["state"].get("notify_level")}}

    # --- new supplement ------------------------------------------------------------------------------------------
    def _supplement(self, event_text: str, results: dict) -> AIMessage:
        review = results.get("review_supplement")
        if review is None:
            text = event_text.split("새 영양제(", 1)[-1].split("):", 1)[-1].split(" / 신고번호")[0].strip()
            return AIMessage(content="", tool_calls=[self._call("review_supplement", product_text=text)])
        if review.get("status") == "needs_confirmation":
            return self._confirm(results, "report_no", lambda no: self._call("review_supplement", report_no=no))
        if review.get("status") != "found":
            return AIMessage(content="", tool_calls=[self._call(
                "conclude", action="silent", reason=f"영양제: {review.get('status')} — 추가하지 않음")])
        name, conf, draft = review["product"]["name"], review["conflicts"], review["draft"]
        if not {"add_supplement", "notify"} & results.keys():
            when = ", ".join(f"{t['time']} {t['label']}" for t in draft["times"])
            level = (review.get("state") or {}).get("notify_level", "include_info")
            consult = [g for g in conf["summary"] if g["resolution"] == "consult" and g["level"] in ("warn", "critical")]
            if consult:
                drugs = ", ".join(sorted({g["drug"] for g in consult}))
                srcs = sorted({x for g in consult for x in g["sources"]})
                return AIMessage(content="", tool_calls=[
                    self._call("add_supplement", draft_id=draft["draft_id"], summary=f"{name} {when} (쉬는 상태로 추가)",
                               paused_reason=f"{drugs} 복용 중: 상담 전까지 시작하지 않기"),
                    self._call("notify", level="warning",
                               message=f"{name}: {drugs}와 함께 먹으면 주의가 필요해요({', '.join(srcs)}). "
                                       "상담 전까지 시작하지 않기를 권해요.",
                               questions=[f"{g['drug']} 복용 중에 {name}({g['name']})을 먹어도 되나요? "
                                          f"({', '.join(g['sources'])})" for g in consult][:3])])
            spacing = [r.split(":")[0] for r in draft.get("spacing_rules", [])]
            calls = [self._call("add_supplement", draft_id=draft["draft_id"],
                                summary=f"{name} {when}" + (f", 간격 규칙 {len(spacing)}개 반영" if spacing else ""))]
            if level == "include_info":
                amounts = ", ".join(f"{i['name']} {i['amount']:g}{i['unit']}" for i in review["ingredients"] if i["amount"])
                tot = "; ".join(f"{t['name']} 합계 {t['total']:g}{t['unit']}"
                                + (f"(상한의 {t['limit']['percent']:g}%)" if t["limit"] else "")
                                for t in review["totals"] if t["overlap"])
                calls.append(self._call("notify", level="info",
                                        message=f"{name}: {amounts}. " + (f"겹치는 성분 {tot}. " if tot else "") + f"{when}에 넣을게요."))
            return AIMessage(content="", tool_calls=calls)
        done = [n for n in ("add_supplement", "notify") if n in results]
        return AIMessage(content="", tool_calls=[self._call(
            "conclude", action="propose", reason=f"{name}: {', '.join(done)}")])

    # --- start check / re-check ---------------------------------------------------------------------------------
    def _routine(self, results: dict) -> AIMessage:
        ev = results["review_event"]
        chk = ev.get("check") or {}
        if not {"update_schedule", "notify"} & results.keys():
            level = (ev.get("state") or {}).get("notify_level", "include_info")
            calls, lines = [], []
            draft = chk.get("draft") or {}
            if draft.get("changes"):
                text = "; ".join(f"{c.get('slot') or c['name']} {','.join(c['from']) or '-'} → {','.join(c['to'])}"
                                 for c in draft["changes"])
                srcs = sorted({f["source"] for f in chk.get("new_findings", []) if f["kind"] == "spacing"})
                calls.append(self._call("update_schedule", draft_id=draft["draft_id"],
                                        summary=f"{text} (간격 규칙 [{', '.join(srcs)}])"))
                lines.append(f"시간표: {text}")
            lines += [f"참고: {f['title']} — {f['text']} [{f['source']}]" for f in chk.get("new_findings", [])
                      if f["kind"] != "spacing"]
            if level == "include_info" and lines:
                calls.append(self._call("notify", level="info", message="\n".join(lines)))
            if calls:
                return AIMessage(content="", tool_calls=calls)
        done = [n for n in ("update_schedule", "notify") if n in results]
        action = "propose" if "update_schedule" in done else "notify" if done else "silent"
        return AIMessage(content="", tool_calls=[self._call("conclude", action=action,
                                                            reason=f"영양제 점검: {', '.join(done) or '할 일 없음'}")])

    # --- step 2 --------------------------------------------------------------------------------------------------
    def _stock_low(self, results: dict) -> AIMessage:
        st = results["stock_status"]
        if st.get("refills_registered"):
            r = st["refills_registered"][0]
            return AIMessage(content="", tool_calls=[self._call(
                "conclude", action="silent", reason=f"{st['name']}: 재처방이 이미 등록됨({r['kind']} {r['date']}). 알림 없음")])
        if "create_refill_reminder" not in results:
            note = (f"{st['name']} 남은 {st['remaining']:g}개, {st['last_dose_on']}까지 먹을 수 있고 {st['runs_out_on']}부터 없어요. "
                    f"{st['visit_by']}까지 병원·약국에 가세요. 가져갈 것: 약 봉투(처방 내역), 남은 약. "
                    "물어볼 것: 같은 용량으로 계속 먹는지, 다음 처방 일수.")
            return AIMessage(content="", tool_calls=[self._call("create_refill_reminder", date=st["visit_by"], note=note)])
        return AIMessage(content="", tool_calls=[self._call("conclude", action="notify",
                                                            reason=f"{st['name']}: 재처방 준비 알림 {st['visit_by']}")])

    def _ended(self, results: dict) -> AIMessage:
        plan = results["draft_restore"]
        writes = {"resume_supplement", "update_schedule", "notify"}
        if not writes & results.keys():
            calls = [self._call("resume_supplement", supplement_id=p["id"]) for p in plan["paused_by_this_prescription"]]
            if plan["changes"]:
                calls.append(self._call("update_schedule", draft_id=plan["draft_id"], summary="처방 전 시간표로 되돌림: " +
                                        "; ".join(f"{c['name']} {','.join(c['from']) or '-'} → {','.join(c['to'])}"
                                                  for c in plan["changes"])))
            level = (results.get("get_state") or {}).get("profile", {}).get("notify_level", "include_info")
            if level == "include_info" and calls:
                names = ", ".join(p["name"] for p in plan["paused_by_this_prescription"])
                calls.append(self._call("notify", level="info",
                                        message=f"{plan['ended']['name']} 처방이 끝났어요. {names} 다시 드셔도 돼요(재개 제안)."))
            if calls:
                return AIMessage(content="", tool_calls=calls)
        done = [n for n in ("resume_supplement", "update_schedule", "notify") if n in results]
        return AIMessage(content="", tool_calls=[self._call(
            "conclude", action="propose" if done else "silent", reason=f"처방 종료: {', '.join(done) or '할 일 없음'}")])
