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
    slots = [f"{m} {relation}".strip() for m in ("아침", "점심", "저녁") if m in text] or ["아침 식후"]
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
        if "find_drug" not in results:
            rx = parse_prescription(event_text.split("처방 문자:", 1)[-1])
            return AIMessage(content="", tool_calls=[self._call("get_state"), self._call("find_drug", name=rx["drug"])])
        hits = results["find_drug"]
        if not hits:
            return AIMessage(content="", tool_calls=[self._call("conclude", action="silent", reason="약을 찾지 못해 판단 보류")])
        drug = hits[0]
        if "check_conflicts" not in results:
            rx = parse_prescription(event_text.split("처방 문자:", 1)[-1])
            return AIMessage(content="", tool_calls=[
                self._call("record_prescription", item_seq=drug["item_seq"], slots=rx["slots"], days=rx["days"],
                           start=rx["start"]),
                self._call("check_conflicts", item_seq=drug["item_seq"])])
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
            for g in consult:
                for product in g["products"]:
                    calls.append(self._call("pause_supplement", supplement=product,
                                            reason=f"{drug['name']}와 {g['ingredient']}: 상담 전까지 함께 먹지 않기를 권함"))
            questions = [f"{g['ingredient']} 제품을 {drug['name']}와 함께 먹어도 되나요? ({', '.join(g['sources'])})"
                         for g in consult]
            questions += [f"{g['ingredient']}의 간격 {g['spacing_hours']}시간이 맞나요? ({', '.join(g['sources'])})"
                          for g in spacing if g["needs_consult"]]
            if consult:
                calls.append(self._call("notify", message="상담 전까지 함께 먹지 않기를 권함. " + " ".join(lines),
                                        level="warning", questions=questions))
            elif level == "include_info" and calls:
                calls.append(self._call("notify", message=" ".join(lines), level="info", questions=questions))
            if calls:
                return AIMessage(content="", tool_calls=calls)
        done = [n for n in ("update_schedule", "pause_supplement", "notify") if n in results]
        action = "propose" if {"update_schedule", "pause_supplement"} & set(done) else "notify" if done else "silent"
        return AIMessage(content="", tool_calls=[self._call("conclude", action=action, reason=f"{drug['name']}: {', '.join(done) or '변경 필요 없음'}")])
