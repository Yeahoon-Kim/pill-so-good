"""Photo input (docs/design.md section 5-3): one vision call reads a pharmacy bag / prescription / SMS screenshot, or a
supplement box / label, into the same kind of text the person would type. The person sees and may correct that text
before it becomes a normal `prescription_added` / `supplement_added` event.

The event keeps the text that was confirmed, what was read (`photo_read`), `source: "photo"` and the image's sha256 and
file name, never the image bytes: a replay is reproducible from text. The bytes go only to this one model call; they are
not written to disk.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

MODEL = os.getenv("PHOTO_MODEL") or "anthropic:claude-haiku-5-5"
MAX_BYTES = 5 * 1024 * 1024
MEDIA = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif", b"RIFF": "image/webp"}
PRICE = {"input": 0.10 / 1e6, "output": 0.50 / 1e6}     # Haiku 5.5, USD per token (same as agent.run)

PRIVACY = ("이름·생년월일·주민번호·주소·전화번호·처방전 번호·병원/의사 이름 같은 개인정보는 읽지도 적지도 마세요. "
           "보이지 않는 값은 지어내지 말고 null로 두세요.")
PROMPTS = {
    "medicine": (
        "이 사진은 약 봉투, 처방전, 또는 약국 문자 화면이다. 약 정보만 읽어 JSON 하나로 답하라(설명 없이). " + PRIVACY + "\n"
        '{"drugs": [{"drug_name": "약 이름 그대로(함량 포함, 예: 쿠파린정5밀리그램)", "per_dose": "1회 양(예: 1정)", '
        '"times_per_day": "예: 1일 1회", "timing": "예: 저녁 식후, 아침 식전(공복)", "days": "예: 7일분"}], '
        '"date": "조제일 YYYY-MM-DD 또는 null", "guidance": "복약지도 문구 또는 null"}'),
    "supplement": (
        "이 사진은 건강기능식품 상자나 라벨이다. 제품 정보만 읽어 JSON 하나로 답하라(설명 없이). " + PRIVACY + "\n"
        '{"name": "제품명 그대로", "manufacturer": "제조사(제조원) 또는 null", "report_no": "품목제조신고번호(숫자만) 또는 null", '
        '"ingredients": [{"name": "영양·기능정보 표의 성분 이름", "amount": 숫자 또는 null, "unit": "mg, µg 등"}]}'),
}


class PhotoError(RuntimeError):
    """Shown to the person as is (Korean)."""


def available() -> tuple[bool, str]:
    """Photo input needs the vision model (an API key). Without one the screen keeps text input only."""
    from dotenv import dotenv_values
    if os.getenv("ANTHROPIC_API_KEY") or dotenv_values(".env").get("ANTHROPIC_API_KEY"):
        return True, ""
    return False, "사진 입력은 API 키가 있을 때만 됩니다(.env의 ANTHROPIC_API_KEY). 글자로 입력은 그대로 됩니다."


def media_type(data: bytes) -> str | None:
    return next((m for sig, m in MEDIA.items() if data.startswith(sig)), None)


def call_model(image_b64: str, mime: str, prompt: str) -> tuple[str, dict]:
    """One vision call (tests replace this function: no network). Returns (text, usage).
    Never traced: with LangSmith tracing on, a traced run would upload the image to LangSmith."""
    from dotenv import load_dotenv
    from langchain.chat_models import init_chat_model
    from langchain_core.messages import HumanMessage
    from langsmith import tracing_context
    load_dotenv()                         # the key from .env when not already in the environment (no override)
    model = init_chat_model(MODEL, max_tokens=800)
    msg = HumanMessage(content=[{"type": "image", "source_type": "base64", "mime_type": mime, "data": image_b64},
                                {"type": "text", "text": prompt}])
    with tracing_context(enabled=False):
        out = model.invoke([msg])
    return out.text, dict(out.usage_metadata or {})


def _json(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise PhotoError("사진에서 약·제품 정보를 읽지 못했어요. 글자가 잘 보이게 다시 찍거나 글자로 입력해 주세요.")
    try:
        return json.loads(m[0])
    except ValueError as e:
        raise PhotoError("사진 읽기 결과를 해석하지 못했어요. 다시 시도하거나 글자로 입력해 주세요.") from e


def medicine_text(f: dict) -> str:
    """Pharmacy-text lines, the same shape as a pharmacy SMS (what the prescription reader expects)."""
    lines = []
    for d in f.get("drugs") or []:
        parts = [d.get(k) for k in ("drug_name", "per_dose", "times_per_day", "timing", "days")]
        lines.append(" ".join(str(p) for p in parts if p))
    if f.get("guidance"):
        lines.append("복약지도: " + re.sub(r"^\s*복약\s*지도\s*[:：]\s*", "", str(f["guidance"])))
    if f.get("date"):
        lines.append(f"조제일자 {f['date']}")
    return "\n".join(lines)


def supplement_text(f: dict) -> str:
    lines = [f"제품명: {f.get('name') or ''}"]
    if f.get("manufacturer"):
        lines.append(f"제조사: {f['manufacturer']}")
    if f.get("report_no"):
        lines.append(f"신고번호: {f['report_no']}")
    for i in f.get("ingredients") or []:
        amt = f" {i['amount']:g}" if isinstance(i.get("amount"), (int, float)) else ""
        lines.append(f"성분: {i.get('name') or ''}{amt} {i.get('unit') or ''}".rstrip())
    return "\n".join(lines)


def parse_supplement_text(text: str) -> dict:
    """The (possibly corrected) '사진에서 읽은 내용' back into fields: name, manufacturer, report_no, ingredients."""
    out: dict = {"name": "", "manufacturer": None, "report_no": None, "ingredients": []}
    for line in (text or "").splitlines():
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if not _ and not out["name"]:
            out["name"] = line.strip()
        elif key == "제품명":
            out["name"] = val
        elif key == "제조사":
            out["manufacturer"] = val or None
        elif key == "신고번호":
            out["report_no"] = re.sub(r"\D", "", val) or None
        elif key == "성분":
            m = re.match(r"(.*?)\s+([\d.,]+)\s*([^\d\s]+)?$", val)
            if m:
                out["ingredients"].append({"name": m[1].strip(), "amount": float(m[2].replace(",", "")),
                                           "unit": (m[3] or "").strip()})
            elif val:
                out["ingredients"].append({"name": val, "amount": None, "unit": ""})
    return out


def extract(data: bytes, filename: str, kind: str) -> dict:
    """{kind, text (editable), fields (photo_read), image {sha256, filename, bytes}, tokens, cost}."""
    if kind not in PROMPTS:
        raise PhotoError("kind는 medicine 또는 supplement 입니다.")
    if not data:
        raise PhotoError("사진 파일이 비어 있어요.")
    if len(data) > MAX_BYTES:
        raise PhotoError(f"사진이 너무 커요({len(data) / 1e6:.1f} MB). 5 MB 이하로 줄여 주세요.")
    mime = media_type(data)
    if not mime:
        raise PhotoError("PNG·JPEG·GIF·WEBP 사진만 읽을 수 있어요.")
    ok, hint = available()
    if not ok:
        raise PhotoError(hint)
    raw, usage = call_model(base64.b64encode(data).decode("ascii"), mime, PROMPTS[kind])
    fields = _json(raw)
    if kind == "medicine":
        drugs = [d for d in fields.get("drugs") or [] if isinstance(d, dict) and d.get("drug_name")]
        if not drugs:
            raise PhotoError("사진에서 약 이름을 찾지 못했어요. 약 이름이 보이게 다시 찍거나 글자로 입력해 주세요.")
        fields["drugs"] = drugs
        fields["drug_name"] = drugs[0]["drug_name"]          # what is compared with the DB record
        text = medicine_text(fields)
    else:
        if not fields.get("name"):
            raise PhotoError("사진에서 제품명을 찾지 못했어요. 제품명이 보이게 다시 찍거나 글자로 입력해 주세요.")
        fields["ingredients"] = [i for i in fields.get("ingredients") or [] if isinstance(i, dict) and i.get("name")]
        text = supplement_text(fields)
    tok = {"input": int(usage.get("input_tokens", 0)), "output": int(usage.get("output_tokens", 0))}
    return {"kind": kind, "text": text, "fields": fields, "model": MODEL, "tokens": tok,
            "cost": tok["input"] * PRICE["input"] + tok["output"] * PRICE["output"],
            "image": {"sha256": hashlib.sha256(data).hexdigest(), "filename": os.path.basename(filename or "photo"),
                      "bytes": len(data)}}
