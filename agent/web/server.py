"""Local web screen (stdlib only): live mode drives agent.run.Session event by event with a person answering the approval
interrupts; record mode reads an existing runs/ directory. Both produce the same JSON view for index.html.

Live runs write runs/web_<ts>_<track>/: trace.jsonl (same format as the CLI replay, plus `profile` lines when the
notify level is switched), state_<track>.db, web_states.jsonl (state after each action, for record mode) and meta.json.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from langchain_core.callbacks import BaseCallbackHandler
from langsmith import tracing_context

from .. import gate, photo
from ..graph import MissingKeyError, load_model, model_label
from ..run import ROOT, Session
from ..state import StateStore, Trace
from . import views

TRACK_NOTE = {"main": "새 처방 S1→S7: 시간 조정 제안·경고·침묵·중복 재처방",
              "P1": "S1과 같은 처방, 알림 수준 '경고만' (개인화)"}
# demo first: the long story is what the screen opens on (live mode's default track)
FIXTURES = [ROOT / "fixtures" / "scenario_demo.json", ROOT / "fixtures" / "scenario_step1.json",
            ROOT / "fixtures" / "scenario_step2.json", ROOT / "fixtures" / "scenario_undo.json",
            ROOT / "fixtures" / "scenario_confirm.json", ROOT / "fixtures" / "scenario_life.json",
            ROOT / "fixtures" / "scenario_digest.json",
            ROOT / "fixtures" / "live_late.json", ROOT / "fixtures" / "live_bp.json", ROOT / "fixtures" / "live_clinics.json"]
DEFAULT_TRACK = "demo"
# "내 정보로 시작": live only. No supplements, no scripted events: the person adds their own prescriptions, supplements
# and doses. Its runs stay on this machine (runs/web_*_mine is gitignored).
MINE = "mine"
# What the live screen's track menu offers: the person's own start and four simulated people. Every other fixture
# track stays available to tests, the CLI replay and the API (POST /api/live/start {"track": ...}).
LIVE_MENU = [(MINE, "★ 내 정보로 시작 · 내 약·영양제를 직접 넣기"),
             ("demo", "모의 사용자 1 · 55세 여성의 4주 (갑상선 약·와파린·항생제·영양제 추가)"),
             ("late", "모의 사용자 2 · 늦게 자고 늦게 일어나는 사람 (수면 제품·항생제·주말 생활 시간)"),
             ("bp", "모의 사용자 3 · 혈압약을 새로 받은 57세 (하루 세 번 약·자기 전 약·코엔자임Q10·비타민 D 상한 초과)"),
             ("clinics", "모의 사용자 4 · 여러 병원을 다니는 82세 (같은 성분 약 두 개·딸이 사 온 홍국)"),
             ("digest", "모의 사용자 5 · 안내를 모아 받는 사람 (21:00 오늘의 요약)")]
MINE_PERSONA = {"note": "직접 넣은 정보의 기록은 이 PC의 runs/ 폴더에만 남고 LangSmith에는 보내지 않습니다. "
                        "Haiku 모델을 고르면 판단을 위해 Anthropic API로는 전달됩니다(stub은 어디에도 보내지 않음).", "age": 50, "sex": "F",
                "life": {"wake": "06:30", "breakfast": "07:00", "lunch": "12:00", "dinner": "19:00", "bed": "23:00"},
                "notify_level": "include_info", "supplements": [], "schedule": {}}
INDEX = Path(__file__).with_name("index.html")
FONTS = Path(__file__).with_name("fonts")      # Pretendard subset (OFL, fonts/LICENSE.txt): served locally, no CDN
RUNS = ROOT / "runs"


PROGRESS_WHAT = {"/api/live/next": "다음 이벤트", "/api/live/decide": "승인·거절 반영",
                 "/api/live/prescription": "처방 문자", "/api/live/taken": "먹었어",
                 "/api/live/add_supplement": "영양제 추가", "/api/live/wrong_item": "다른 제품이에요",
                 "/api/live/life": "생활 시간 바꿈", "/api/live/digest": "요약 받기 설정"}
CORRECTIONS = {"/api/live/untake": "dose_untaken", "/api/live/stock": "stock_set", "/api/live/revert": "revert",
               "/api/live/cancel": "prescription_cancel", "/api/live/supplement": "supplement_set"}


class Progress(BaseCallbackHandler):
    """What the agent is doing right now, from LangChain callbacks during agent.invoke (the trace only gets the tool
    calls after invoke returns). Read by GET /api/live/progress while the POST that started the work is still running.

    `delay` (seconds, AGENT_WEB_DELAY_MS) slows every model call: only for checking the progress bubble with the
    instant stub model. Default 0."""

    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.lock = threading.Lock()
        self.state: dict = {"active": False, "run": 0}

    def begin(self, what: str) -> None:
        with self.lock:
            self.state = {"active": True, "run": self.state["run"] + 1, "what": what, "started": time.time(),
                          "steps": [], "thinking": False, "model_calls": 0, "ended": None}

    def end(self) -> None:
        with self.lock:
            self.state.update(active=False, thinking=False, ended=time.time())
            for st in self.state.get("steps", []):
                st["done"] = True

    def snapshot(self) -> dict:
        with self.lock:
            out = copy.deepcopy(self.state)
        if out.get("started"):
            out["elapsed"] = round((out.get("ended") or time.time()) - out.pop("started"), 1)
            out.pop("ended", None)
        return out

    # --- callbacks (agent thread) ---
    def on_chat_model_start(self, serialized, messages, **kw) -> None:
        with self.lock:
            if self.state["active"]:
                self.state["thinking"] = True
                self.state["model_calls"] += 1
        if self.delay:
            time.sleep(self.delay)

    def on_llm_end(self, response, **kw) -> None:
        names = []
        for gens in response.generations:
            for g in gens:
                msg = getattr(g, "message", None)
                names += [tc["name"] for tc in (getattr(msg, "tool_calls", None) or [])]
        with self.lock:
            if not self.state["active"]:
                return
            self.state["thinking"] = False
            for st in self.state["steps"]:
                st["done"] = True
            for n in names:
                lab = views.step_label(n)
                if self.state["steps"] and self.state["steps"][-1]["label"] == lab:
                    continue
                self.state["steps"].append({"tool": n, "label": lab, "done": False})

    def on_tool_end(self, output, **kw) -> None:
        name = kw.get("name")
        with self.lock:
            for st in self.state.get("steps", []):
                if not st["done"] and (name is None or st["tool"] == name):
                    st["done"] = True
                    break


def demo_products() -> list[dict]:
    """Suggestions for the live '영양제 추가' box: the demo DB's products (names as on the box), addable ones first."""
    from ..tools import open_kb
    kb = open_kb()
    try:
        rows = kb.execute("select p.name, d.slot, d.role, p.manufacturer, (select count(*) from products q where "
                          "q.name = p.name) from demo_products d join products p using (report_no) "
                          "order by d.role = 'addable' desc, d.role = 'alternative' desc, d.rowid").fetchall()
    finally:
        kb.close()
    # value: what the box puts in the input; a name several makers use carries the maker, or it would need a pick
    return [{"name": n, "slot": s, "role": r, "value": f"{n} ({m})" if k > 1 and m else n} for n, s, r, m, k in rows]


_SUGGEST_KB = None


def product_info(data) -> dict:
    """{report_no: {name, manufacturer, ingredients: ["칼슘 600 mg", …]}} for every supplement any state shows, so the
    screen names the exact registered product and what is in it (not only its kind, '칼슘+비타민 D')."""
    from ..match import product_row
    from ..tools import open_kb
    nos: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            for s in x.get("supplements") or []:
                if isinstance(s, dict) and s.get("report_no"):
                    nos.add(str(s["report_no"]))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(data)
    if not nos:
        return {}
    kb = open_kb()
    try:
        out = {}
        for no in sorted(nos):
            p = product_row(kb, no)
            if p:
                out[no] = {"name": p["name"], "manufacturer": p["manufacturer"],
                           "ingredients": [f"{i['name']} {i['amount']:g} {i['unit']}" for i in p["ingredients"]
                                           if i["amount"] is not None]}
        return out
    finally:
        kb.close()


def product_suggestions(q: str) -> dict:
    """GET /api/products?q=…: up to 8 catalog products for what is typed so far (agent/match.py suggest)."""
    global _SUGGEST_KB
    from ..match import suggest
    from ..tools import open_kb
    if _SUGGEST_KB is None:
        _SUGGEST_KB = open_kb()
    with _suggest_lock:
        return suggest(_SUGGEST_KB, q)


import threading as _threading
_suggest_lock = _threading.Lock()


def _squash(text: str) -> str:
    import re
    return re.sub(r"\s+", "", text or "")


def read_photo(body: dict) -> dict:
    """POST /api/live/photo {kind: medicine|supplement, filename, data: base64 or a data: URL}. One model call; the
    image is not stored. Nothing is recorded until the person sends the (corrected) text."""
    import base64
    import binascii
    data = str(body.get("data") or "")
    if data.startswith("data:"):
        data = data.split(",", 1)[-1]
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(HTTPStatus.BAD_REQUEST, "사진 데이터를 읽지 못했어요.")
    try:
        return photo.extract(raw, str(body.get("filename") or "photo"), str(body.get("kind") or ""))
    except photo.PhotoError as e:
        raise ApiError(HTTPStatus.BAD_REQUEST, str(e))


def mine_profile(me: dict) -> dict:
    try:
        age = int(me.get("age", MINE_PERSONA["age"]))
    except (TypeError, ValueError):
        raise ApiError(HTTPStatus.BAD_REQUEST, "나이는 숫자로 적어 주세요.") from None
    if not 1 <= age <= 120:
        raise ApiError(HTTPStatus.BAD_REQUEST, "나이는 1~120 사이로 적어 주세요.")
    sex = me.get("sex", MINE_PERSONA["sex"])
    if sex not in ("F", "M"):
        raise ApiError(HTTPStatus.BAD_REQUEST, "성별을 골라 주세요.")
    return {"age": age, "sex": sex}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def tracks() -> dict[str, dict]:
    out = {}
    for path in FIXTURES:
        fx = json.loads(path.read_text(encoding="utf-8"))
        for t in fx["tracks"]:
            out[t["id"]] = {"id": t["id"], "fixture": path.relative_to(ROOT).as_posix(), "note": t.get("note") or TRACK_NOTE.get(t["id"], ""),
                            "events": len([e for e in t["events"] if e["type"] != "user_decision"]),
                            "persona": fx["persona"], "track": t}
    out[MINE] = {"id": MINE, "fixture": "", "note": "내 정보로 시작 · 영양제 0개에서 내 약·영양제를 직접 넣기", "events": 0,
                 "persona": MINE_PERSONA, "track": {"id": MINE, "events": []}}
    return out


def persona_summary(persona: dict) -> dict:
    life = persona.get("life", {})
    if not persona.get("supplements"):
        return {"text": f"{persona.get('age')}세 {'여성' if persona.get('sex') == 'F' else '남성'} · 내 정보로 시작 · "
                        f"아침 {life.get('breakfast')} / 점심 {life.get('lunch')} / 저녁 {life.get('dinner')}",
                "note": persona.get("note", "")}
    return {"text": f"{persona.get('age')}세 {'여성' if persona.get('sex') == 'F' else '남성'} · 영양제 "
                    f"{len(persona.get('supplements', []))}개("
                    + ", ".join(s["slot"] for s in persona.get("supplements", [])) + ") · "
                    f"아침 {life.get('breakfast')} / 점심 {life.get('lunch')} / 저녁 {life.get('dinner')}",
            "note": persona.get("note", "")}


def _readonly_store(path: Path) -> StateStore | None:
    if not path.exists():
        return None
    store = StateStore.__new__(StateStore)
    store.path = str(path)
    store.db = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True, check_same_thread=False)
    store.db.row_factory = sqlite3.Row
    return store


def render(records: list[dict], stores: dict[str, StateStore | None], snapshots: list[dict]) -> dict:
    steps = views.build_steps(records)
    for st in steps:
        store = stores.get(st["track"])
        st["evidence"] = views.evidence(st)
        st["cards"] = [{"actions": [{**views.describe_action(a, store), "blocked": p}
                                    for a, p in zip(it["actions"], it["policy"])]} for it in st["interrupts"]]
        tok = (st["final"] or {}).get("tokens") or {"input": 0, "output": 0}
        st["tokens"], st["cost"] = tok, views.cost(tok)
        st["expect"] = ((st["event"] or {}).get("expect") or {}).get("action")
        st["plain_steps"] = views.plain_steps([t["name"] for t in st["tools"]])
        if st["type"] in ("supplement_added", "wrong_item"):
            st["product"] = views.product_summary(st)
        st["item"] = views.confirmed_item(st)
        if st["type"] == "dose_taken":       # what was taken: what the gate recorded (old runs have no items)
            d = (st["gate"] or {}).get("detail") or {}
            got = [{"ref": r["ref"], "name": r["name"]} for r in d.get("recorded", []) + d.get("duplicate", [])]
            st["taken_items"] = got or [{"ref": None, "name": i} for i in (st["event"] or {}).get("items", [])]
    views.reminder_intakes(steps, stores)
    states = views.step_states(steps, snapshots)
    final_only = False
    for st in steps:          # no per-step snapshot (CLI replay): the track's state at the end of the run
        if st["key"] not in states and stores.get(st["track"]) is not None:
            try:
                states[st["key"]] = {**views.state_view(stores[st["track"]], st["at"] or ""), "final_only": True}
                final_only = True
            except (sqlite3.Error, KeyError):     # state DB from an older schema
                pass
    views.add_nutrition(steps, states, stores)
    total = {"input": sum(s["tokens"]["input"] for s in steps), "output": sum(s["tokens"]["output"] for s in steps)}
    return {"steps": steps, "states": states, "final_only": final_only, "outputs": views.outputs(steps),
            "tokens": total, "cost": views.cost(total)}


# --- live mode --------------------------------------------------------------------------------------------------

class Live:
    def __init__(self, track_id: str, model, label: str, out_dir: Path, progress: Progress | None = None,
                 me: dict | None = None):
        info = tracks().get(track_id)
        if not info:
            raise ApiError(HTTPStatus.NOT_FOUND, f"트랙 {track_id} 없음")
        if track_id == MINE:          # the person's own age and sex (they set the upper limits); life times via 생활 시간
            info = {**info, "persona": {**info["persona"], **mine_profile(me or {})}}
        self.track_id, self.label, self.persona = track_id, label, info["persona"]
        self.out = out_dir
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "trace.jsonl").unlink(missing_ok=True)
        (self.out / "web_states.jsonl").unlink(missing_ok=True)
        self.trace = Trace(self.out / "trace.jsonl")
        self.session = Session(info["track"], info["persona"], model, self.out, self.trace)
        if progress is not None:
            self.session.callbacks.append(progress)
        # The fixture's user_decision events are the simulated user's answers: here a person answers instead.
        self.events = [e for e in info["track"]["events"] if e["type"] != "user_decision"]
        self.i, self.n_user, self.n_dec = 0, 0, 0
        self.clock = (self.events[0].get("at") or "")[:16] if self.events else datetime.now().strftime("%Y-%m-%dT%H:%M")
        self.snapshots: list[dict] = []
        (self.out / "meta.json").write_text(json.dumps(
            {"mode": "live", "model": label, "fixture": info["fixture"], "track": track_id, "persona": self.persona,
             "started": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1), encoding="utf-8")
        self._snap()

    @property
    def store(self) -> StateStore:
        return self.session.store

    def _snap(self) -> None:
        snap = {"n": len(self.trace.records), "track": self.track_id,
                "state": views.state_view(self.store, self.clock)}
        self.snapshots.append(snap)
        with (self.out / "web_states.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(snap, ensure_ascii=False, default=str) + "\n")

    def _need_no_pending(self) -> None:
        if self.session.pending:
            raise ApiError(HTTPStatus.CONFLICT, "승인 대기 중인 제안이 있습니다. 먼저 승인 또는 거절을 눌러 주세요.")

    def _handle(self, event: dict) -> None:
        if event.get("at"):
            self.clock = event["at"][:16]
        self.session.handle(event)
        self._end_of_track()
        self._snap()

    def _end_of_track(self) -> bool:
        """The last event is done and nothing waits for an answer: what the digest still holds goes out now, at its own
        time (the replay's finish_day; the same 오늘의 요약 bubble). Returns whether something was delivered."""
        if self.i < len(self.events) or self.session.pending or self.session.queued:
            return False
        n = len(self.session.digests)
        self.session.finish_day()
        return len(self.session.digests) > n

    def next(self) -> None:
        self._need_no_pending()
        if self.i >= len(self.events):
            if self._end_of_track():              # advancing past the end: the waiting digest (e.g. switched on late)
                self._snap()
                return
            raise ApiError(HTTPStatus.CONFLICT, "이 트랙의 이벤트를 모두 처리했습니다.")
        event = copy.deepcopy(self.events[self.i])
        self.i += 1
        self._handle(event)

    def _uid(self) -> str:
        self.n_user += 1
        return f"U{self.n_user}"

    @staticmethod
    def _photo_fields(ph: dict | None) -> dict:
        """What a photo event records: source, the image's hash and file name (never the bytes)."""
        if not ph:
            return {}
        img = ph.get("image") or {}
        return {"source": "photo", "image": {"sha256": str(img.get("sha256") or ""),
                                             "filename": str(img.get("filename") or "")}}

    def prescription(self, text: str, at: str | None, ph: dict | None = None) -> None:
        self._need_no_pending()
        if not text.strip():
            raise ApiError(HTTPStatus.BAD_REQUEST, "처방 문자를 입력해 주세요.")
        event = {"id": self._uid(), "type": "prescription_added", "at": (at or self.clock)[:16], "text": text.strip(),
                 **self._photo_fields(ph)}
        if ph:
            fields = dict(ph.get("fields") or {})
            # a drug name the person corrected away is no longer what the photo is compared on
            if fields.get("drug_name") and _squash(fields["drug_name"]) not in _squash(text):
                fields.pop("drug_name")
            event["photo_read"] = fields
        self._handle(event)

    def add_supplement(self, text: str, at: str | None, ph: dict | None = None, report_no: str = "") -> None:
        """'영양제 추가': the product name as on the box (supplement_added; the gate / agent decide). From a photo: the
        confirmed '사진에서 읽은 내용' (제품명 / 제조사 / 신고번호 / 성분 lines)."""
        self._need_no_pending()
        if not text.strip():
            raise ApiError(HTTPStatus.BAD_REQUEST, "영양제 제품 이름을 입력해 주세요.")
        event = {"id": self._uid(), "type": "supplement_added", "at": (at or self.clock)[:16], "text": text.strip()}
        if report_no and not ph:      # picked from the suggestion list: that exact record
            event["report_no"] = str(report_no).strip()
        if ph:
            fields = photo.parse_supplement_text(text)
            if not fields["name"]:
                raise ApiError(HTTPStatus.BAD_REQUEST, "제품명 줄이 비어 있어요.")
            event.update(text=fields["name"], photo_read=fields, **self._photo_fields(ph))
            if fields.get("report_no"):
                event["report_no"] = fields["report_no"]
        self._handle(event)

    def wrong_item(self, target: str) -> None:
        """'다른 제품이에요' on an earlier prescription / supplement whose DB record was settled."""
        self._need_no_pending()
        if not ((self.session.seen.get(target or "") or {}).get("item") or {}).get("id"):
            raise ApiError(HTTPStatus.BAD_REQUEST, "확인한 제품이 있는 항목에서만 고를 수 있어요.")
        self._handle({"id": self._uid(), "type": "wrong_item", "at": self.clock, "target": target})

    def taken(self, at: str | None, items: list[str] | None, slot: str | None = None) -> None:
        """'먹었어': items = refs or names (empty = everything due at the slot); slot = that dose time (the reminder's,
        or the checklist's nearest slot). Without a slot the gate picks the nearest one."""
        self._need_no_pending()
        items = [i for i in (items or []) if str(i).strip()]
        event = {"id": self._uid(), "type": "dose_taken", "at": (at or self.clock)[:16], "items": items}
        if slot:
            event["slot"] = slot[:16]
        if slot and not items:
            raise ApiError(HTTPStatus.BAD_REQUEST, "먹은 항목을 하나 이상 골라 주세요.")
        self._handle(event)

    def taken_options(self) -> dict | None:
        """For the bottom '먹었어' checklist: the nearest dose slot to the clock and what is due then."""
        if not self.clock:
            return None
        slot = gate.nearest_slot(self.store, self.clock)
        return {"slot": slot, "items": gate.due_at(self.store, slot)} if slot else {"slot": None, "items": []}

    # --- the person's own corrections (rule gate, no approval): see gate.UNDO ----------------------------------------
    def correct(self, type_: str, fields: dict) -> None:
        p = self.session.pending            # undoing a life change may withdraw the proposal it caused (still waiting)
        if not (type_ == "revert" and p and str(p["row"]["event"]).startswith(f"{fields.get('target')}>")):
            self._need_no_pending()
        allowed = {"dose_untaken": ("ref", "slot", "items"), "stock_set": ("item_seq", "count"),
                   "revert": ("target",), "prescription_cancel": ("target", "item_seq"),
                   "supplement_set": ("supplement", "active", "time")}[type_]
        event = {"id": self._uid(), "type": type_, "at": (fields.get("at") or self.clock)[:16],
                 **{k: fields[k] for k in allowed if fields.get(k) not in (None, "", [])}}
        if type_ == "stock_set" and "count" not in event:
            raise ApiError(HTTPStatus.BAD_REQUEST, "남은 개수를 입력해 주세요.")
        if type_ in ("revert",) and not event.get("target"):
            raise ApiError(HTTPStatus.BAD_REQUEST, "되돌릴 항목(target)이 없습니다.")
        self._handle(event)

    def life_changed(self, life: dict) -> None:
        """The person edits her daily times (wake / breakfast / lunch / dinner / bed): same path as a replay event."""
        self._need_no_pending()
        life = {k: str(v).strip() for k, v in (life or {}).items() if k in gate.LIFE_KEYS and str(v).strip()}
        if not life:
            raise ApiError(HTTPStatus.BAD_REQUEST, "바꿀 시각을 하나 이상 입력해 주세요.")
        self._handle({"id": self._uid(), "type": "life_changed", "at": self.clock, "life": life})

    def decide(self, decisions: dict[str, str], message: str | None, choice: str | None = None) -> None:
        if not self.session.pending:
            raise ApiError(HTTPStatus.CONFLICT, "승인할 제안이 없습니다.")
        bad = {v for v in decisions.values()} - {"approve", "reject"}
        if bad or not decisions:
            raise ApiError(HTTPStatus.BAD_REQUEST, "결정은 approve 또는 reject 입니다.")
        self.n_dec += 1
        event = {"id": f"결정{self.n_dec}", "type": "user_decision", "at": self.clock, "decisions": dict(decisions)}
        if message:
            event["reject_message"] = message
        if choice:                                 # confirm_item: the candidate's id, or "none" (목록에 없음)
            event["choice"] = str(choice)
        self.session._decide(event, rounds=1)     # answers only this interrupt; a new one waits for the person
        self._end_of_track()
        self._snap()

    def set_clock(self, at: str) -> None:
        self.clock = at[:16]
        self.session.tick(self.clock)          # a digest whose time has come goes out
        self._snap()

    def set_digest(self, on: bool, at: str | None) -> None:
        """'요약 받기': the person's opt-in to get non-urgent (info) notifications once a day. Turning it off sends what waits."""
        import re
        if at and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(at).strip()):
            raise ApiError(HTTPStatus.BAD_REQUEST, "요약 시각은 HH:MM 형식이어야 해요.")
        cfg = self.session.set_digest({"on": bool(on), "at": at}, self.clock)
        self.trace.log("profile", track=self.track_id, digest=cfg, at=self.clock)
        self._snap()

    def set_level(self, level: str) -> None:
        if level not in views.LEVEL_LABEL:
            raise ApiError(HTTPStatus.BAD_REQUEST, "notify_level은 include_info 또는 warning_only")
        self.store.set_profile(notify_level=level)
        self.trace.log("profile", track=self.track_id, notify_level=level, at=self.clock)
        self._snap()

    def view(self) -> dict:
        data = render(self.trace.records, {self.track_id: self.store}, self.snapshots)
        pending = None
        if self.session.pending:
            p = self.session.pending
            pending = {"event": p["row"]["event"],
                       "actions": [{**views.describe_action(a, self.store), "blocked": pol}
                                   for a, pol in zip(p["actions"], p["policy"])]}
        nxt = self.events[self.i] if self.i < len(self.events) else None
        run_dir = self.out.relative_to(ROOT).as_posix() if self.out.is_relative_to(ROOT) else str(self.out)
        out = {"mode": "live", "model": self.label, "track": self.track_id, "run_dir": run_dir,
                "persona": persona_summary(self.persona), "clock": self.clock, "pending": pending,
                "next_event": nxt and {"id": nxt["id"], "type": views.TYPE_LABEL.get(nxt["type"], nxt["type"]),
                                       "at": (nxt.get("at") or "")[:16]},
                "remaining": len(self.events) - self.i, "current_state": views.state_view(self.store, self.clock),
                "taken_options": self.taken_options(),
                "notify_level": self.store.profile().get("notify_level"), "life": self.store.life(),
                "digest": self.store.digest(), "digest_pending": len(self.store.digest_pending()), **data}
        out["products"] = product_info({"a": data, "b": out["current_state"]})
        return out


# --- record mode ------------------------------------------------------------------------------------------------

def list_runs() -> list[dict]:
    out = []
    for trace in RUNS.glob("**/trace.jsonl"):
        d = trace.parent
        rel = d.relative_to(ROOT).as_posix()
        meta = _meta(d)
        trs = sorted({p.stem[6:] for p in d.glob("state_*.db")})
        out.append({"path": rel, "model": meta.get("model", ""), "tracks": trs, "mtime": trace.stat().st_mtime})
    return sorted(out, key=lambda r: -r["mtime"])


def _meta(d: Path) -> dict:
    if (d / "meta.json").exists():
        return json.loads((d / "meta.json").read_text(encoding="utf-8"))
    md = d / "summary.md"
    if md.exists():
        head = md.read_text(encoding="utf-8").splitlines()[0]
        parts = head.split(" — ")
        if len(parts) >= 2:
            return {"model": parts[1].strip()}
    return {}


def run_view(rel: str, roots: tuple[Path, ...] = (RUNS,)) -> dict:
    d = (ROOT / rel).resolve()          # an absolute rel stays absolute
    if not any(r.resolve() in d.parents for r in roots) or not (d / "trace.jsonl").exists():
        raise ApiError(HTTPStatus.NOT_FOUND, f"기록 {rel} 없음 (runs/ 아래 trace.jsonl이 있는 폴더)")
    records = views.read_trace(d / "trace.jsonl")
    track_ids = list(dict.fromkeys(r.get("track", "") for r in records))
    stores = {t: _readonly_store(d / f"state_{t}.db") for t in track_ids}
    snaps = []
    if (d / "web_states.jsonl").exists():
        snaps = views.read_trace(d / "web_states.jsonl")
    meta = _meta(d)
    persona = meta.get("persona") or json.loads(FIXTURES[0].read_text(encoding="utf-8"))["persona"]
    data = render(records, stores, snaps)
    levels = {}
    for t, s in stores.items():
        try:
            levels[t] = s.profile().get("notify_level") if s else None
        except sqlite3.Error:
            levels[t] = None
    for s in stores.values():
        if s:
            s.db.close()
    return {"mode": "record", "model": meta.get("model", ""), "run_dir": rel, "persona": persona_summary(persona),
            "tracks": track_ids, "levels": levels, **data, "products": product_info(data)}


# --- HTTP -------------------------------------------------------------------------------------------------------

LOCAL = "local"            # the session of a request without X-Session (one person on their own PC, tests)
MAX_SESSIONS = 40          # public demo: each browser tab is its own session; the oldest idle one goes first


class App:
    def __init__(self, default_model: str | None = None, out_root: Path | None = None, public: bool = False):
        self.public = public                      # public demo: keyless stub only, runs kept out of the run list
        self.default_model = "stub" if public else default_model
        self.out_root = out_root or RUNS          # where live runs are written (tests use a temp dir)
        self.models: dict[str, object] = {}
        self.sessions: OrderedDict[str, dict] = OrderedDict()   # sid -> {"live": Live | None, "progress": Progress}
        self.lock = threading.Lock()
        self._delay = float(os.getenv("AGENT_WEB_DELAY_MS") or 0) / 1000

    def session(self, sid: str = LOCAL) -> dict:
        s = self.sessions.get(sid)
        if s is None:
            s = self.sessions[sid] = {"live": None, "progress": Progress(self._delay)}
            while len(self.sessions) > MAX_SESSIONS:
                self.sessions.popitem(last=False)
        self.sessions.move_to_end(sid)
        return s

    @property
    def live(self) -> Live | None:            # the local session's run (one-person use and tests)
        return self.session(LOCAL)["live"]

    @property
    def progress(self) -> Progress:
        return self.session(LOCAL)["progress"]

    def model(self, name: str | None):
        if self.public:
            name = "stub"                         # never a paid model on the public demo, whatever the page asks
        name = name or self.default_model
        key = name or "default"
        if key not in self.models:
            try:
                model = load_model(name)
            except MissingKeyError:
                raise ApiError(HTTPStatus.BAD_REQUEST, "ANTHROPIC_API_KEY가 없습니다(.env). 키 없이 보려면 모델을 stub으로 고르세요.")
            self.models[key] = model
        return self.models[key]

    def meta(self, sid: str = LOCAL) -> dict:
        trs = tracks()
        return {"default_model": self.default_model or os.getenv("AGENT_MODEL") or "기본(Haiku)",
                "tracks": [{k: v for k, v in t.items() if k in ("id", "fixture", "note", "events")} for t in trs.values()],
                "menu": [{"id": i, "label": label, "events": trs[i]["events"]} for i, label in LIVE_MENU if i in trs],
                "runs": list_runs(), "live": self.session(sid)["live"] is not None, "products": demo_products(),
                "public": self.public,
                "photo": dict(zip(("available", "hint"), photo.available())),
                "persona": persona_summary(next(iter(trs.values()))["persona"])}

    def post(self, path: str, body: dict, sid: str = LOCAL) -> dict:
        """"내 정보로 시작" holds a real person's medicines: nothing it does is traced to LangSmith, whatever .env says
        (load_model re-reads .env, so an environment variable alone would not hold)."""
        live = self.session(sid)["live"]
        mine = (body.get("track") == MINE) if path == "/api/live/start" else (live is not None and live.track_id == MINE)
        if mine:
            with tracing_context(enabled=False):
                return self._post(path, body, sid)
        return self._post(path, body, sid)

    def _post(self, path: str, body: dict, sid: str) -> dict:
        ses = self.session(sid)
        if path == "/api/live/photo":
            if self.public:
                raise ApiError(HTTPStatus.BAD_REQUEST, "공개 체험판에서는 사진 읽기를 쓰지 않습니다. 글로 넣어 주세요.")
            return read_photo(body)
        if path == "/api/live/start":
            model = self.model(body.get("model") or None)
            track = body.get("track") or DEFAULT_TRACK
            out = self.out_root / f"web_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{track}"
            ses["live"] = Live(track, model, model_label(model), out, ses["progress"], me=body.get("me"))
            if self.public and track == MINE:
                ses["live"].persona = {**ses["live"].persona, "note": "공개 체험판: 넣은 정보는 이 서버에 잠깐 남고, 서버가 다시 켜지면 지워집니다. 실제 개인정보는 넣지 마세요."}
            return ses["live"].view()
        live = ses["live"]
        if live is None:
            raise ApiError(HTTPStatus.CONFLICT, "실시간 세션이 없습니다. 트랙을 골라 시작해 주세요.")
        ses["progress"].begin(PROGRESS_WHAT.get(path, path.rsplit("/", 1)[-1]))
        try:
            self._live_post(live, path, body)
        finally:
            ses["progress"].end()
        return live.view()

    def _live_post(self, live: Live, path: str, body: dict) -> None:
        if path == "/api/live/next":
            live.next()
        elif path == "/api/live/decide":
            live.decide(body.get("decisions") or {}, body.get("message"), body.get("choice"))
        elif path == "/api/live/prescription":
            live.prescription(body.get("text", ""), body.get("at"), body.get("photo"))
        elif path == "/api/live/add_supplement":
            live.add_supplement(body.get("text", ""), body.get("at"), body.get("photo"), body.get("report_no") or "")
        elif path == "/api/live/wrong_item":
            live.wrong_item(body.get("target", ""))
        elif path == "/api/live/taken":
            live.taken(body.get("at"), body.get("items"), body.get("slot"))
        elif path in CORRECTIONS:
            live.correct(CORRECTIONS[path], body)
        elif path == "/api/live/clock":
            live.set_clock(body.get("at", live.clock))
        elif path == "/api/live/life":
            live.life_changed(body.get("life") or {})
        elif path == "/api/live/digest":
            live.set_digest(bool(body.get("on")), body.get("at"))
        elif path == "/api/live/profile":
            live.set_level(body.get("notify_level", ""))
        else:
            raise ApiError(HTTPStatus.NOT_FOUND, path)

    def get(self, path: str, query: dict, sid: str = LOCAL) -> dict:
        if path == "/api/meta":
            return self.meta(sid)
        if path == "/api/live/progress":
            return self.session(sid)["progress"].snapshot()
        if path == "/api/live/view":
            live = self.session(sid)["live"]
            if live is None:
                raise ApiError(HTTPStatus.CONFLICT, "실시간 세션이 없습니다.")
            return live.view()
        if path == "/api/run":     # public: only the committed runs, never another visitor's live run
            return run_view((query.get("path") or [""])[0], (RUNS,) if self.public else (RUNS, self.out_root))
        raise ApiError(HTTPStatus.NOT_FOUND, path)


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        app_ = app        # tests reach the App through the server's handler class
        def log_message(self, fmt, *args):     # quiet: one line per request without bodies
            print(f"[web] {self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}")

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _sid(self) -> str:
            sid = self.headers.get("X-Session") or ""
            return sid if re.fullmatch(r"[A-Za-z0-9_-]{8,64}", sid) else LOCAL

        def _run(self, fn) -> None:
            try:
                with app.lock:
                    self._json(HTTPStatus.OK, fn())
            except ApiError as e:
                self._json(e.status, {"error": str(e)})
            except Exception as e:   # agent / model errors: show on screen, keep the server up
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(e).__name__}: {str(e)[:500]}"})

        def do_GET(self):
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                self._send(HTTPStatus.OK, INDEX.read_bytes(), "text/html; charset=utf-8")
            elif url.path.startswith("/fonts/"):          # whitelist of the files in fonts/, never a path join
                name = url.path[len("/fonts/"):]
                files = {f.name: f for f in FONTS.glob("*.woff2")} if FONTS.is_dir() else {}
                if name in files:
                    self._send(HTTPStatus.OK, files[name].read_bytes(), "font/woff2")
                else:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            elif url.path == "/api/live/progress":       # answered while a POST holds the lock
                ses = app.sessions.get(self._sid())
                self._json(HTTPStatus.OK, ses["progress"].snapshot() if ses else Progress().snapshot())
            elif url.path == "/api/products":             # '영양제 추가' suggestions over the whole catalog (no lock)
                self._json(HTTPStatus.OK, product_suggestions((parse_qs(url.query).get("q") or [""])[0]))
            elif url.path.startswith("/api/"):
                self._run(lambda: app.get(url.path, parse_qs(url.query), self._sid()))
            else:
                self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        def do_POST(self):
            url = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            except ValueError:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "JSON 본문이 아닙니다"})
                return
            self._run(lambda: app.post(url.path, body, self._sid()))

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8765, model: str | None = None,
          out_root: Path | None = None, public: bool = False) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(App(model, out_root, public)))
