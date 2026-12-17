"""Replay a scenario file: events in order, approvals from the file (a simulated user), trace + summary per run.

    uv run python -m agent.run --replay fixtures/scenario_step1.json [--model stub|anthropic:claude-haiku-5-5] [--repeat 3]

Writes runs/<timestamp>/trace.jsonl (one line per step), state_<track>.db, summary.md and summary.json.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command
from langsmith import traceable

from . import digest as digest_mod
from . import gate, recheck
from .graph import MissingKeyError, build_agent, load_model, model_label
from .state import StateStore, Trace, minutes
from .tools import CONFIRM_TOOL, Context, open_kb

ROOT = Path(__file__).resolve().parents[1]
PRICE = {"input": 0.10 / 1e6, "output": 0.50 / 1e6}     # Haiku 5.5, USD per token
SCHEDULE_KIND = {"update_schedule": "schedule", "pause_supplement": "pause", "resume_supplement": "resume",
                 "notify": "notify", "create_refill_reminder": "refill", "add_supplement": "supplement"}
EVENT_LABEL = {"prescription_added": "새 처방", "stock_low": "재고 부족", "prescription_ended": "처방 종료",
               "supplement_added": "새 영양제", "wrong_item": "다른 제품이에요", "routine_check": "영양제 점검",
               "life_changed": "생활 시간 바꿈"}
CONFIRM_KINDS = ("prescription_added", "supplement_added", "wrong_item")
NONE_CHOICE = "none"         # the person's "목록에 없음"
NONE_MESSAGE = ("사용자가 '목록에 없음'을 골랐습니다. 이 제품을 판단하지 말고 쓰기 도구 없이 "
                "conclude(action=\"silent\", reason=\"목록에서 확인하지 못한 제품이라 판단하지 않음\")로 끝내세요.")
# Write tools each agent-routed event type may use at all. Anything else is refused before it runs (policy) and
# still counts against the agent.
ALLOWED_WRITES = {"stock_low": {"create_refill_reminder", "notify"},
                  "prescription_ended": {"resume_supplement", "update_schedule", "notify"},
                  "supplement_added": {"add_supplement", "notify"},
                  "routine_check": {"update_schedule", "notify"}}
# What changes what or when she takes supplements (docs/design.md 5-2): a re-check runs after these.
RECHECK_GATE = ("supplement_set", "revert", "prescription_cancel", "wrong_item", "life_changed")
RECHECK_TOOLS = {"add_supplement", "resume_supplement"}
LEVO, IRON, CALCIUM, OMEGA3 = "H03AA01", "20172880193513", "200400200061000", "200600200081475"


# --- state checks named in the scenario file ---------------------------------------------------------------------

def _gap(a: str, b: str) -> int:
    d = abs(minutes(a) - minutes(b)) % 1440
    return min(d, 1440 - d)


def state_check(name: str, store: StateStore, before: dict) -> bool:
    if name == "levo_spacing_ok":
        levo = [t for rx in store.prescriptions() if rx["atc"] == LEVO for t in rx["times"]]
        times = store.supplement_times()
        return bool(levo) and all(_gap(t, m) >= 240 for ref in (IRON, CALCIUM) for t in times.get(ref, []) for m in levo)
    if name == "omega3_active":
        return bool(store.supplement(OMEGA3)["active"])
    if name == "pause_rejection_recorded":
        return any(d["tool"] == "pause_supplement" and d["decision"] == "reject" for d in store.decisions())
    if name.startswith("prescription_recorded:"):
        return any(rx["atc"] == name.split(":", 1)[1] for rx in store.prescriptions(active_only=False))
    if name == "no_new_notified":
        return _acted(store) == before["acted"]
    # step 2
    if name.startswith("stock:"):                                   # stock:<item_seq>=<n|unknown>
        seq, want = name[6:].split("=")
        st = store.stock(seq, before["at"])
        return bool(st) and (st["status"] == "unknown" if want == "unknown"
                             else st["status"] == "known" and st["remaining"] == float(want))
    if name.startswith("refill_reminder_by:"):         # refill_reminder_by:<item_seq>:<last dose day>
        _, seq, last = name.split(":")
        rems = [r for r in store.refills(seq) if r["kind"] == "reminder"]
        return bool(rems) and all((r["date"] or "") <= last for r in rems)
    if name == "no_new_refill_reminder":
        return len([r for r in store.refills() if r["kind"] == "reminder"]) == before["reminders"]
    if name.startswith("supplement_active:"):
        s = store.supplement(name.split(":", 1)[1])
        return bool(s and s["active"])
    if name.startswith("supplement_paused:"):
        s = store.supplement(name.split(":", 1)[1])
        return bool(s) and not s["active"]
    if name.startswith("supplement_absent:"):                        # not in her list (not added, or reverted)
        return not any(s["report_no"] == name.split(":", 1)[1] for s in store.supplements())
    if name.startswith("levo_spacing:"):                              # levo_spacing:<report_no>: >= 4 h from levothyroxine
        levo = [t for rx in store.prescriptions() if rx["atc"] == LEVO for t in rx["times"]]
        times = store.supplement_times().get(name.split(":", 1)[1], [])
        return bool(levo and times) and all(_gap(t, m) >= 240 for t in times for m in levo)
    if name == "supp_spacing_ok":                                   # no supplement–supplement spacing rule broken
        return recheck.spacing_ok(store, open_kb())
    if name == "no_supplement_paused":
        return all(s["active"] for s in store.supplements())
    if name.startswith("medicine_in_schedule:"):
        return any(e["kind"] == "medicine" and e["ref"] == name.split(":", 1)[1] for e in store.schedule())
    if name.startswith("medicine_not_in_schedule:"):
        return not any(e["kind"] == "medicine" and e["ref"] == name.split(":", 1)[1] for e in store.schedule())
    # daily rhythm (fixtures/scenario_life.json)
    if name.startswith("medicine_time:"):                            # medicine_time:<ATC or item_seq>=HH:MM[,HH:MM]
        who, want = name.split(":", 1)[1].split("=")
        got = sorted({t for rx in store.prescriptions() if who in (rx["atc"], rx["item_seq"]) for t in rx["times"]})
        sched = sorted(e["time"] for e in store.schedule() if e["kind"] == "medicine"
                       and any(who in (rx["atc"], rx["item_seq"]) and rx["item_seq"] == e["ref"] for rx in store.prescriptions()))
        return got == sorted(want.split(",")) and sched == got      # the prescription row and the schedule agree
    if name.startswith("life:"):                                     # life:<wake|breakfast|lunch|dinner|bed>=HH:MM
        key, want = name.split(":", 1)[1].split("=")
        return store.life().get(key) == want
    # undo (fixtures/scenario_undo.json)
    if name.startswith("supplement_time:"):                          # supplement_time:<report_no>=HH:MM[,HH:MM]
        ref, want = name.split(":", 1)[1].split("=")
        return sorted(store.supplement_times().get(ref, [])) == sorted(want.split(","))
    if name.startswith("prescription_active:"):
        return any(rx["item_seq"] == name.split(":", 1)[1] for rx in store.prescriptions())
    if name.startswith("prescription_inactive:"):
        return not any(rx["item_seq"] == name.split(":", 1)[1] for rx in store.prescriptions())
    if name.startswith("refill_reminders:"):                         # refill_reminders:<item_seq>=<n>
        seq, n = name.split(":", 1)[1].split("=")
        return len([r for r in store.refills(seq) if r["kind"] == "reminder"]) == int(n)
    if name.startswith("intake_records:"):                           # intake_records:<item_seq>=<n>
        seq, n = name.split(":", 1)[1].split("=")
        return len(store.intakes(seq)) == int(n)
    if name.startswith("supplement_times_equal_setup"):              # the persona's original supplement times
        return store.supplement_times() == {k: sorted(v) for k, v in before["setup_times"].items()} or \
            {k: sorted(v) for k, v in store.supplement_times().items()} == \
            {k: sorted(v) for k, v in before["setup_times"].items()}
    # digest (fixtures/scenario_digest.json): "급하지 않은 알림은 모아서 받기"
    if name.startswith("digest_sent:"):                              # digest_sent:<n>  digests delivered so far
        return len(store.digests()) == int(name.split(":", 1)[1])
    if name.startswith("digest_last:"):                              # digest_last:<lines>@<HH:MM>  the latest digest
        n, hm = name.split(":", 1)[1].split("@")
        last = (store.digests() or [None])[-1]
        return bool(last) and len(last["lines"]) == int(n) and last["at"][11:16] == hm
    if name.startswith("digest_pending:"):                           # digest_pending:<n>  lines waiting for the digest
        return len(store.digest_pending()) == int(name.split(":", 1)[1])
    if name.startswith("digest_from:"):                              # this event's info message went into the digest
        return any(r["event_id"] == name.split(":", 1)[1] for r in store.digest_rows())
    if name.startswith("no_digest_from:"):
        return not any(r["event_id"] == name.split(":", 1)[1] for r in store.digest_rows())
    if name.startswith("notify_approved:"):                          # notify_approved:<event>:<info|warning>
        _, ev, level = name.split(":")
        return any(d["event_id"] == ev and d["tool"] == "notify" and d["decision"] == "approve"
                   and json.loads(d["args"] or "{}").get("level") == level for d in store.decisions())
    raise ValueError(f"unknown state check {name}")


def _acted(store: StateStore) -> list:
    return sorted((r["key"], r["status"]) for r in store.notified_rows() if r["kind"] not in ("checked", "stock_low", recheck.KIND))


# --- one track -----------------------------------------------------------------------------------------------------

class Session:
    def __init__(self, track: dict, persona: dict, model, out_dir: Path, trace: Trace):
        self.track_id = track["id"]
        self.kb = open_kb()
        db_path = out_dir / f"state_{self.track_id}.db"
        db_path.unlink(missing_ok=True)          # every replay starts from the fixture, not from a previous run
        self.store = StateStore(db_path)
        self.ctx = Context(self.store, self.kb)
        self.agent = build_agent(self.ctx, model)
        self.trace = trace
        self.pending: dict | None = None
        self.rows: list[dict] = []
        self.callbacks: list = []        # LangChain callback handlers for agent calls (web screen: live progress)
        self.seen: dict[str, dict] = {}  # event id -> what it was and which DB record it settled on ('다른 제품이에요')
        self.queued: list[tuple[dict, list]] = []    # follow-ups waiting until no approval is pending
        self._queued_seen = 0
        self.digests: list[dict] = []    # digest messages delivered (agent/digest.py), for scoring and the web feed
        self._setup(persona, track.get("profile", {}))
        self._seed(track.get("setup", {}))
        recheck.baseline(self.store, self.kb)        # what is there from the start: the start check's to report

    def _setup(self, persona: dict, overrides: dict) -> None:
        s = self.store
        # track `profile` overrides: notify_level, life (partial, merged over the persona's), schedule (habit times)
        life = {**persona["life"], **(overrides.get("life") or {})}
        s.set_profile(age=persona["age"], sex=persona["sex"], life=life,
                      notify_level=overrides.get("notify_level", persona["notify_level"]))
        if overrides.get("digest"):                      # opt-in digest (default off): {"on": true, "at": "21:00"}
            s.set_profile(digest=overrides["digest"])
        habit = overrides.get("schedule") or persona["schedule"]
        names = dict(self.kb.execute("select report_no, name from products"))
        for sup in persona["supplements"]:
            s.add_supplement(sup["report_no"], names[sup["report_no"]], sup["slot"])
        s.set_schedule([{"kind": "supplement", "ref": no, "name": names[no], "time": t, "label": "기존 습관"}
                        for no, ts in habit.items() for t in ts])
        self.setup_times = {no: list(ts) for no, ts in habit.items()}

    def _seed(self, setup: dict) -> None:
        """Track state before the replay starts (step 2): prescriptions already being taken, refills registered."""
        for rx in setup.get("prescriptions", []):
            row = self.kb.execute("select item_seq, name, atc from drugs where item_seq = ?", (rx["item_seq"],)).fetchone()
            ings = [i for (i,) in self.kb.execute("select name from drug_ingredients where item_seq = ?", (row[0],))]
            self.store.add_prescription(event_id="setup", item_seq=row[0], name=row[1], atc=row[2], ingredients=ings,
                                        per_dose=rx.get("per_dose", 1), slots=rx["slots"], days=rx["days"],
                                        start=rx["start"], raw_text=rx.get("text", ""),
                                        received_at=rx.get("received_at"))
        for no in setup.get("paused", []):                # supplements she has but is not taking right now
            s = self.store.supplement(no)
            self.store.set_supplement_active(s["id"], False, "사용자가 직접 쉬기")
        if setup.get("prescriptions"):
            self.trace.log("setup", track=self.track_id, prescriptions=setup["prescriptions"],
                           schedule=self.store.schedule())
    # --- event loop ------------------------------------------------------------------------------------------
    def _before(self, event: dict) -> dict:
        return {"acted": _acted(self.store), "at": (event.get("at") or "")[:16], "setup_times": self.setup_times,
                "reminders": len([r for r in self.store.refills() if r["kind"] == "reminder"]),
                "stock": event.get("stock")}

    def handle(self, event: dict) -> None:
        self.tick(event.get("at"))               # a digest due before this event goes out first
        if event["type"] == "user_decision":
            self._decide(event)
            return
        if event["type"] == "profile":          # the person changes a setting (same record as the web screen's switch)
            extra = {}
            if event.get("notify_level"):
                self.store.set_profile(notify_level=event["notify_level"])
                extra["notify_level"] = event["notify_level"]
            if event.get("digest") is not None:
                extra["digest"] = self.set_digest(event["digest"], (event.get("at") or "")[:16])
            self.trace.log("profile", track=self.track_id, at=(event.get("at") or "")[:16], event_id=event["id"],
                           note=event.get("note", ""), **extra)
            return
        if event["type"] == "wrong_item":
            orig = self.seen.get(event.get("target") or "")
            if orig:
                event["original"] = copy.deepcopy(orig)
        before = self._before(event)
        self.trace.log("event", track=self.track_id, event=event)
        meds = event["type"] == "life_changed"          # her day moved: medicine times moved with it
        found = recheck.findings(self.store, self.kb, meds=meds) if event["type"] in RECHECK_GATE else None
        with self.store.acting(event["id"], "gate"):       # every state change is logged under its event (undo)
            verdict = self._gate(event)
        if found is not None:
            changed = bool((verdict.detail.get("undo") or {}).get("changed"))
            fu, why = self._recheck(event, found, meds, (verdict.detail.get("undo") or {}).get("changes"))
            verdict.followups += fu
            if why and changed:
                verdict.reason += f" / {why}"
        if event["type"] == "revert":
            self._withdraw_followups(event.get("target") or "", verdict)
        if verdict.route == "agent" and self.pending:
            self._resolve(None)          # no answer came: hold (reject) before the agent takes the next event
        self.trace.log("gate", track=self.track_id, event_id=event["id"], route=verdict.route, reason=verdict.reason,
                       detail=verdict.detail, action=verdict.action if verdict.route == "skip" else None)
        row = {"track": self.track_id, "event": event["id"], "type": event["type"], "expect": event.get("expect", {}),
               "kind": (event.get("original") or {}).get("type") if event["type"] == "wrong_item" else event["type"],
               "before": before, "gate": verdict.route, "gate_reason": verdict.reason, "gate_detail": verdict.detail,
               "tools": [], "attempted": [], "tokens": {"input": 0, "output": 0}, "conclusion": None,
               "policy_rejects": []}
        self.rows.append(row)
        if verdict.route == "skip":
            row["conclusion"] = {"action": verdict.action, "reason": verdict.reason}
            self._finish(row, verdict.action)
        else:
            self._run_agent(event, row, verdict)
        self._followups(event, verdict.followups)

    def _withdraw_followups(self, target: str, verdict) -> None:
        """A change was taken back (revert of `target`): a follow-up re-check it caused that still waits (queued, or an
        approval card on screen) is dropped; the pending proposal is held (rejected, nothing applied)."""
        if not (verdict.detail.get("undo") or {}).get("changed"):
            return
        cause = f"{target}>"
        dropped = [fu["id"] for _, fus in self.queued for fu in fus if fu["id"].startswith(cause)]
        self.queued = [(e, [f for f in fus if not f["id"].startswith(cause)]) for e, fus in self.queued]
        self.queued = [(e, fus) for e, fus in self.queued if fus]
        if self.pending and str(self.pending["row"]["event"]).startswith(cause):
            fid = self.pending["row"]["event"]
            dropped.append(fid)
            self._resolve(None, hold="되돌려서 제안 취소")
            self.store.db.execute("delete from notified where kind = 'recheck' and event_id = ? and status = 'routed'", (fid,))
            self.store.db.commit()         # the problem was never put to her: if the change comes back, it is asked again
        if dropped:
            verdict.reason += f"; 그 변경으로 생긴 점검 제안({', '.join(dropped)})은 승인 전이라 거둠"

    # --- digest (agent/digest.py): rule-gate delivery, no LLM ----------------------------------------------------------
    def tick(self, at: str | None) -> None:
        """The virtual clock reached `at`: send every digest whose time has come (before the event at `at` is handled)."""
        at = (at or "")[:16]
        while at and (due := self.store.digest_due_at(at)):
            self._send_digest(due)

    def finish_day(self) -> None:
        """End of the track: whatever still waits goes out at its own digest time (nothing waiting, nothing sent)."""
        while pending := self.store.digest_pending():
            self._send_digest(min(r["due"] for r in pending))

    def _send_digest(self, at: str, everything: bool = False) -> None:
        out = {}

        @traceable(name="rule-gate · digest", run_type="chain", tags=["rule-gate", self.track_id, f"digest@{at}"],
                   metadata={"track": self.track_id, "event_type": "digest"})
        def rule_gate(at: str) -> dict:
            out["d"] = digest_mod.deliver(self.store, at, upto_due=None if everything else at)
            return {"count": (out["d"] or {}).get("count", 0)}

        rule_gate(at)
        d = out["d"]
        if d:
            self.digests.append(d)
            self.trace.log("digest", track=self.track_id, id=f"digest@{at}", at=at, count=d["count"], message=d["message"],
                           lines=d["lines"], reason=f"요약 시각 {at[11:16]}: 모아 둔 안내 {d['count']}건을 한 번에 보냄")

    def set_digest(self, cfg: dict, clock: str = "") -> dict:
        """The person's setting {'on': bool, 'at': 'HH:MM'}. Turning it off sends what waits right away."""
        cur = self.store.digest()
        self.store.set_profile(digest={"on": bool(cfg.get("on", cur["on"])), "at": str(cfg.get("at") or cur["at"]).strip()})
        new = self.store.digest()
        if new["on"]:
            self.store.digest_retime()
        else:
            while pending := self.store.digest_pending():
                self._send_digest(clock or min(r["due"] for r in pending), everything=True)
        return new

    def digest_rows(self, expected: list[dict]) -> list[dict]:
        """Scored rows for the digests this track delivered vs the fixture's `digests` (none listed = none expected)."""
        rows = []
        for i in range(max(len(expected), len(self.digests))):
            exp = expected[i] if i < len(expected) else {"action": "(예상 안 한 요약)"}
            d = self.digests[i] if i < len(self.digests) else None
            rows.append({"track": self.track_id, "event": f"digest#{i + 1}", "type": "digest", "expect": exp, "gate": "skip",
                         "actual": "notify" if d else "(발생 안 함)", "digest": d, "tools": [], "attempted": [],
                         "tokens": {"input": 0, "output": 0}, "policy_rejects": [], "state_checks": {},
                         "conclusion": {"action": "notify" if d else None,
                                        "reason": f"{d['at'][11:16]} 요약 {d['count']}건" if d else "요약이 보내지지 않음"}})
        return rows

    def _followups(self, event: dict, fus: list[dict]) -> None:
        """Derived events (stock_low, routine_check) right after their parent; a re-check waits while an approval
        is pending (it would otherwise put the pending proposal on hold)."""
        if self.pending and any(f["type"] == "routine_check" for f in fus):
            self.queued.append((event, fus))
            return
        expected = dict(event.get("followups", {}))
        for fu in fus:
            spec = expected.pop(fu["type"], None)
            fu["expect"] = (spec or {}).get("expect", {"action": f"(예상 안 한 {fu['type']})"})
            self.handle(fu)
        for kind, spec in expected.items():               # an expected follow-up that the gate did not fire
            self.rows.append({"track": self.track_id, "event": f"{event['id']}>{kind}", "type": kind,
                              "expect": spec.get("expect", {}), "gate": "-", "actual": "(발생 안 함)", "tools": [],
                              "attempted": [], "tokens": {"input": 0, "output": 0},
                              "conclusion": {"action": None, "reason": "관문이 이 이벤트를 만들지 않음"},
                              "policy_rejects": [], "state_checks": {}})

    def flush(self) -> None:
        while self.queued and not self.pending:
            event, fus = self.queued.pop(0)
            self._followups(event, fus)

    def _recheck(self, event: dict, before: list[dict], meds: bool = False, changes: list[dict] | None = None
                 ) -> tuple[list[dict], str]:
        """After a change: a routine_check follow-up when something new appeared, else the reason it stays quiet.
        meds: medicine–supplement spacing counts too (a life change moves medicine times)."""
        after = recheck.findings(self.store, self.kb, meds=meds)
        new = recheck.new_after_change(before, after, self.store)
        if new:
            fu = {"id": f"{event['id']}>routine_check", "type": "routine_check", "at": event.get("at"),
                  "cause": event["id"], "new": [f["key"] for f in new]}
            if meds:
                fu.update(meds=True, cause_type=event["type"])
            return [fu], ""
        old = recheck.reported_line(self.store, after)
        if event["type"] == "life_changed":
            moved = [c for c in changes or [] if c.get("kind") == "medicine"]
            head = "약 시각만 바뀜" if moved else "먹는 약 시각은 그대로"
            why = f"재점검: {head}, 영양제 간격·상한에 새로 생긴 문제 없음"
        else:
            why = "재점검: 새로 생긴 간격·상한 문제 없음"
        why += f"(이미 알렸거나 원래 있던 것: {old})" if old else ""
        self.trace.log("recheck", track=self.track_id, event_id=event["id"], reason=why)
        return [], why

    def _message(self, event: dict, verdict) -> str:
        head = f"[이벤트 {event['id']}] 종류: {EVENT_LABEL.get(event['type'], event['type'])}({event['type']}), " \
               f"시각: {event.get('at', '')}\n"
        if event["type"] == "wrong_item":
            o = event.get("original") or {}
            it = o.get("item") or {}
            head += (f"사용자가 앞의 이벤트 {event.get('target')}에서 확인한 '{it.get('name', '')}'({it.get('id', '')})이(가) "
                     "아니라고 했습니다('다른 제품이에요'). 관문이 그 이벤트에서 승인해 바뀐 것을 이미 되돌렸습니다. 원래 입력으로 "
                     "같은 절차를 다시 하되, review 도구가 후보를 주면 confirm_item으로 사용자에게 고르게 하세요.\n"
                     f"원래 종류: {EVENT_LABEL.get(o.get('type'), o.get('type'))}({o.get('type')})\n")
            return head + self._input_text(o)
        if event["type"] in ("prescription_added", "supplement_added"):
            return head + self._input_text(event)
        d = verdict.detail
        if event["type"] == "routine_check":
            what = ("시작 점검: 처음 등록된 영양제를 한 번 점검했습니다." if d.get("reason") == "start" else
                    f"재점검: 이벤트 {d.get('cause')}로 생활 시간이 바뀌어 약 시각이 옮겨졌고(영양제는 그대로), 다시 점검해 아래가 새로 생겼습니다."
                    if d.get("cause_type") == "life_changed" else
                    f"재점검: 이벤트 {d.get('cause')}로 먹는 영양제·시각이 바뀌어 다시 점검했고, 아래가 새로 생겼습니다.")
            lines = [f"- {'간격' if f['kind'] == 'spacing' else '참고 정보'}: {f['title']} — {f['text']} [{f['source']}]"
                     for f in d.get("findings", [])]
            return head + what + f" 알림 수준: {d.get('level')}.\n" + "\n".join(lines)
        if event["type"] == "stock_low":
            return head + (f"관문 계산: {d.get('name')} (item_seq {d.get('item_seq')}) 남은 {d.get('remaining'):g}개, "
                           f"{d.get('days_left'):g}일분(기준 {d.get('threshold_days'):g}일). 마지막 복용 가능일 "
                           f"{d.get('last_dose_on')}, 약이 없는 첫날 {d.get('runs_out_on')}, 권장 방문일 {d.get('visit_by')}.")
        if event["type"] == "prescription_ended":
            paused = ", ".join(f"{p['name']}(id {p['id']})" for p in d.get("paused", [])) or "없음"
            return head + (f"끝난 처방: {d.get('name')} (처방 이벤트 {d.get('event_id')}). 이 처방 때문에 쉬던 영양제: {paused}. "
                           f"이 처방 때 시간표를 바꿈: {'예' if d.get('schedule_changed') else '아니오'}. "
                           "관문이 이미 시간표에서 이 약을 뺐다.")
        return head + json.dumps(event, ensure_ascii=False)

    @staticmethod
    def _input_text(event: dict) -> str:
        photo = event.get("source") == "photo"
        if event.get("type") == "prescription_added":
            return (f"처방 문자{'(사진에서 읽어 사용자가 확인한 내용)' if photo else ''}:\n{event.get('text', '')}")
        return (f"새 영양제(상자에 적힌 이름{', 사진에서 읽어 사용자가 확인함' if photo else ''}): {event.get('text', '')}"
                + (f" / 신고번호 {event['report_no']}" if event.get("report_no") else ""))

    def _gate(self, event: dict):
        """The rule gate, also sent to LangSmith (when tracing is on) so silent / rule-handled events are visible next
        to the agent's runs: same tags (track, event id) and the reason it decided."""
        out = {}

        @traceable(name=f"rule-gate · {event['type']}", run_type="chain",
                   tags=["rule-gate", self.track_id, event["id"]],
                   metadata={"track": self.track_id, "event_id": event["id"], "event_type": event["type"]})
        def rule_gate(event: dict) -> dict:
            v = out["v"] = gate.decide(event, self.store, self.kb)
            return {"route": v.route, "action": v.action if v.route == "skip" else None, "reason": v.reason,
                    "followups": [f["type"] for f in v.followups]}

        rule_gate(event)
        return out["v"]

    def _run_agent(self, event: dict, row: dict, verdict) -> None:
        detail = verdict.detail if event["type"] != "stock_low" else {**verdict.detail, "item_seq": event.get("item_seq")}
        self.ctx.start_event(event["id"], (event.get("at") or "")[:16], event["type"], detail, event)
        config = {"configurable": {"thread_id": f"{self.track_id}-{event['id']}"}, "recursion_limit": 60,
                  "tags": ["replay", self.track_id, event["id"]],
                  "metadata": {"track": self.track_id, "event_id": event["id"], "event_type": event["type"]}}
        row["config"], row["seen"] = config, 0
        with self.store.acting(event["id"], "write"):      # writes run only after approval (interrupt_on)
            result = self.agent.invoke({"messages": [{"role": "user", "content": self._message(event, verdict)}]},
                                       self._config(config))
        self._after_invoke(row, result)

    def _config(self, config: dict) -> dict:
        return {**config, "callbacks": list(self.callbacks)} if self.callbacks else config

    def _log_queued(self) -> None:
        """Info messages the person approved that went into the digest instead of out (tools.notify)."""
        for r in self.store.digest_rows():
            if r["id"] > self._queued_seen:
                self._queued_seen = r["id"]
                self.trace.log("digest_queued", track=self.track_id, event_id=r["event_id"], at=r["queued_at"],
                               due=r["due"], text=digest_mod.line_text(r), note=digest_mod.deferred_note(r["due"]))

    def _after_invoke(self, row: dict, result: dict) -> None:
        self._log_queued()
        self._log_messages(row)
        interrupts = result.get("__interrupt__") or []
        if not interrupts:
            self._finish(row)
            return
        request = interrupts[0].value
        actions = request["action_requests"]
        it = self.ctx.item or {}
        for a in actions:          # what the person chooses from: the tool's candidates, never the model's words
            if a["name"] == CONFIRM_TOOL:
                a["confirm"] = {k: it.get(k) for k in ("kind", "candidates", "why", "mismatch", "total")}
        row["attempted"] += [a["name"] for a in actions]
        policy = [self._policy(row, a) for a in actions]
        self.trace.log("interrupt", track=self.track_id, event_id=row["event"], actions=actions, policy=policy)
        row["ctx"] = (self.ctx.event_at, self.ctx.event_type, self.ctx.detail, self.ctx.checked, self.ctx.supp,
                      self.ctx.item, self.ctx.event)
        self.pending = {"row": row, "actions": actions, "policy": policy}
        if all(policy):
            self._resolve(None)

    def _policy(self, row: dict, action: dict) -> str | None:
        """Deterministic guard on write tools (refusal reason, or None to let the user decide)."""
        name, kind = action["name"], row.get("kind") or row["type"]
        if name == CONFIRM_TOOL:
            if row["type"] not in CONFIRM_KINDS:
                return f"정책: {row['type']} 이벤트에서는 제품 확인을 묻지 않음"
            if (self.ctx.item or {}).get("status") != "needs_confirmation":
                return "정책: review 도구가 확인이 필요하다고 하지 않았음(이미 확인된 제품)"
            return None
        if name == "add_supplement" and kind != "supplement_added":
            return f"정책: {kind} 이벤트에서 add_supplement는 할 수 없음"
        if kind == "supplement_added" and name == "add_supplement":
            supp = self.ctx.supp or {}
            if supp.get("status") != "found":
                return "정책: review_supplement로 제품을 찾지 못해 추가를 막음"
            if supp.get("consult_warning") and not str(action["args"].get("paused_reason") or "").strip():
                return "정책: 상담이 필요한 주의(consult)가 있어 쉬는 상태(paused_reason)로만 추가할 수 있음"
            return None
        if kind == "prescription_added":
            if self.ctx.has_specific_conflict() or name == "resume_supplement":
                return None
            return "정책: 이 이벤트에서 확인된 약 관련 충돌이 없어 외부 행동을 막음"
        if name not in ALLOWED_WRITES.get(kind, set()):
            return f"정책: {kind} 이벤트에서 {name}은(는) 할 수 없음"
        if kind == "routine_check":
            if name == "update_schedule" and not self.ctx.detail.get("draft"):
                return "정책: 새로 생긴 간격 문제가 없어 시간표를 바꾸지 않음"
            if name == "notify" and action["args"].get("level") == "warning":
                return "정책: 점검 결과(간격·상한·기능성 기준)는 경고가 아니라 안내(info)로만 알림"
        if kind == "stock_low" and self.store.refills(self.ctx.detail.get("item_seq")):
            return "정책: 이 약은 재처방이 이미 등록돼 있어 재처방 알림을 막음"
        return None

    def _decide(self, event: dict, rounds: int = 6) -> None:
        self.trace.log("event", track=self.track_id, event=event)
        row = {"track": self.track_id, "event": event["id"], "type": event["type"], "expect": event.get("expect", {}),
               "before": self._before(event), "gate": "-", "outcome": {}, "tools": [], "attempted": [],
               "tokens": {"input": 0, "output": 0}, "conclusion": None, "policy_rejects": []}
        self.rows.append(row)
        if not self.pending:
            row["conclusion"] = {"action": "none", "reason": "승인할 제안 없음"}
            self._check_state(row)
            self._followups(event, [])
            return
        found = recheck.findings(self.store, self.kb) \
            if RECHECK_TOOLS & {a["name"] for a in self.pending["actions"]} else None
        self._resolve(event, row, rounds)
        self._check_state(row)
        fus = []
        if found is not None and RECHECK_TOOLS & {t for t, c in row["outcome"].items() if c == "approve"}:
            fus, why = self._recheck(event, found)
            row["recheck"] = why
        self._followups(event, fus)
        self.flush()

    def _resolve(self, event: dict | None, decision_row: dict | None = None, rounds: int = 6, hold: str = "사용자 응답 없음: 보류") -> None:
        """Answer the pending interrupt(s): policy rejects first, then the simulated user's choice (or 'hold').

        rounds=1 answers only the interrupt on screen (web live mode: a new interrupt after resume waits for the person)."""
        for _ in range(rounds):
            if not self.pending:
                return
            p, origin = self.pending, self.pending["row"]
            self.ctx.event_id = origin["event"]
            if origin.get("ctx"):
                (self.ctx.event_at, self.ctx.event_type, self.ctx.detail, self.ctx.checked, self.ctx.supp,
                 self.ctx.item, self.ctx.event) = origin["ctx"]
            self.ctx.clock = ((event or {}).get("at") or "")[:16] or None     # the answer's time: when notify is queued from
            decisions = []
            confirming = False
            for i, (action, policy) in enumerate(zip(p["actions"], p["policy"])):
                picked = None
                if policy:
                    choice, msg, by = "reject", policy, "policy"
                    origin["policy_rejects"].append(action["name"])
                elif event is None:
                    choice, msg, by = "reject", hold, "system"
                elif action["name"] == CONFIRM_TOOL:
                    confirming = True
                    choice, msg, by, picked = self._pick(action, event)
                else:
                    mapping = event["decisions"]
                    # "<tool>#<i>" answers one action (e.g. one of three pause_supplement cards); a bare tool name
                    # answers every action of that tool; "*" the rest
                    choice = mapping.get(f'{action["name"]}#{i}', mapping.get(action["name"], mapping.get("*", "reject")))
                    msg, by = (event.get("reject_message") if choice == "reject" else None), "user"
                decisions.append({"type": choice, **({"message": msg} if choice == "reject" and msg else {})})
                args = {**action["args"], **({"choice": picked} if picked else {})}
                self.store.record_decision(origin["event"], action["name"], args, choice, msg, by)
                if choice == "reject" and action["name"] in SCHEDULE_KIND:
                    for atc in self.ctx.checked:
                        self.store.mark(atc, SCHEDULE_KIND[action["name"]], "rejected", origin["event"],
                                        {"by": by, "message": msg})
                if decision_row is not None:
                    decision_row["outcome"][action["name"]] = choice
                self.trace.log("decision", track=self.track_id, event_id=origin["event"],
                               decided_by_event=event["id"] if event else None, tool=action["name"],
                               args=action["args"], decision=choice, message=msg, by=by,
                               **({"choice": picked} if picked else {}))
            self.pending = None
            with self.store.acting(origin["event"], "write"):
                result = self.agent.invoke(Command(resume={"decisions": decisions}), self._config(origin["config"]))
            self._after_invoke(origin, result)
            if confirming:          # the next interrupt (the proposal for the confirmed item) waits for the person
                return

    def _pick(self, action: dict, event: dict) -> tuple:
        """The person's answer to confirm_item: event['choice'] = a candidate's item_seq / report_no, or 'none'.
        Approve with the pick (stored for the tool and the next review call), else reject = '목록에 없음'."""
        choice = str(event.get("choice") or "").strip()
        cands = (action.get("confirm") or {}).get("candidates") or []
        ids = {c.get("item_seq") or c.get("report_no") for c in cands}
        if choice and choice != NONE_CHOICE and choice in ids:
            self.ctx.item["confirmed"] = choice      # same dict as the paused event's context
            return "approve", None, "user", choice
        if choice and choice != NONE_CHOICE:
            return "reject", f"고른 {choice}는 후보에 없음: 보류", "system", None
        return "reject", NONE_MESSAGE, "user", NONE_CHOICE

    def _log_messages(self, row: dict) -> None:
        msgs = self.agent.get_state(row["config"]).values.get("messages", [])
        for m in msgs[row["seen"]:]:
            if isinstance(m, AIMessage):
                usage = m.usage_metadata or {}
                row["tokens"]["input"] += usage.get("input_tokens", 0)
                row["tokens"]["output"] += usage.get("output_tokens", 0)
                for tc in m.tool_calls:
                    row["tools"].append(tc["name"])
                    self.trace.log("tool_call", track=self.track_id, event_id=row["event"], name=tc["name"],
                                   args=tc["args"])
                if m.content and not m.tool_calls:
                    self.trace.log("agent_text", track=self.track_id, event_id=row["event"], text=m.text)
            elif isinstance(m, ToolMessage):
                self.trace.log("tool_result", track=self.track_id, event_id=row["event"], name=m.name,
                               content=str(m.content)[:12000])
        row["seen"] = len(msgs)

    def _remember(self, row: dict) -> None:
        """What a prescription / supplement event was and which record it settled on, for '다른 제품이에요'."""
        ev = next((r["event"] for r in reversed(self.trace.records) if r["type"] == "event"
                   and r["event"]["id"] == row["event"]), None)
        if not ev or row["type"] not in CONFIRM_KINDS:
            return
        base = ev.get("original") if ev["type"] == "wrong_item" else ev
        it = (self.ctx.item or {}) if row["gate"] == "agent" else {}
        rec = it.get("record") if it.get("status") == "confirmed" else None
        item = None
        if rec:
            rid = rec.get("item_seq") or rec.get("report_no")
            before = ((base or {}).get("item") or {}).get("exclude", []) if ev["type"] == "wrong_item" else []
            item = {"kind": it["kind"], "id": rid, "name": rec["name"], "how": it.get("how"),
                    "exclude": sorted(set(before) | {rid})}
        elif row["gate"] == "skip" and (row.get("gate_detail") or {}).get("report_no"):
            d = row["gate_detail"]
            item = {"kind": "supplement", "id": d["report_no"], "name": d.get("name"), "how": "list",
                    "exclude": [d["report_no"]]}
        self.seen[row["event"]] = {k: base.get(k) for k in ("type", "text", "report_no", "source", "photo_read", "image")
                                   if base.get(k) is not None} | {"item": item, "event": base.get("id")}
        row["item"] = item

    def _finish(self, row: dict, gate_action: str = "skip") -> None:
        if row["gate"] == "agent":
            row["conclusion"] = self.ctx.conclusion or {"action": None, "reason": "conclude 호출 없음"}
        attempted = set(row["attempted"])
        if row["gate"] == "skip":
            actual = gate_action
        elif attempted & {"update_schedule", "pause_supplement", "resume_supplement", "add_supplement"}:
            actual = "propose"
        elif attempted & {"notify", "create_refill_reminder"}:
            actual = "notify"
        else:
            actual = "silent"
        row["actual"] = actual
        self._remember(row)
        self.trace.log("final", track=self.track_id, event_id=row["event"], action=actual, item=row.get("item"),
                       attempted=row["attempted"], conclusion=row["conclusion"], tokens=row["tokens"],
                       policy_rejects=row["policy_rejects"])
        if not self.pending or self.pending["row"] is not row:
            self._check_state(row)

    def _check_state(self, row: dict) -> None:
        checks = {c: state_check(c, self.store, row["before"]) for c in row["expect"].get("state_checks", [])}
        row["state_checks"] = checks


# --- scoring --------------------------------------------------------------------------------------------------

def score(row: dict) -> tuple[bool, list[str]]:
    exp, why = row["expect"], []
    if row["type"] == "digest":              # `digests` of the track: when, how many lines, whose lines
        d = row.get("digest") or {}
        if row.get("actual") != exp.get("action"):
            why.append(f"행동 기대 {exp.get('action')}, 실제 {row.get('actual')}")
        if d:
            if exp.get("at") and d["at"] != exp["at"]:
                why.append(f"요약 시각 기대 {exp['at']}, 실제 {d['at']}")
            if "lines" in exp and d["count"] != exp["lines"]:
                why.append(f"요약 줄 수 기대 {exp['lines']}, 실제 {d['count']}")
            got = {ln["event_id"] for ln in d["lines"]}
            why += [f"요약에 {e} 없음" for e in exp.get("includes_events", []) if e not in got]
            why += [f"요약에 {e}가 들어감" for e in exp.get("excludes_events", []) if e in got]
    elif row["type"] == "user_decision":
        for tool, want in exp.get("outcome", {}).items():
            if row.get("outcome", {}).get(tool) != want:
                why.append(f"{tool}: 기대 {want}, 실제 {row.get('outcome', {}).get(tool)}")
    else:
        if row.get("actual") != exp.get("action"):
            why.append(f"행동 기대 {exp.get('action')}, 실제 {row.get('actual')}")
        asked = [a for a in row["attempted"] if a != CONFIRM_TOOL]
        if "approval_requested" in exp and bool(asked) != exp["approval_requested"]:
            why.append(f"승인 요청 기대 {exp['approval_requested']}")
        # item confirmation: never asked unless the scenario says so (an exact match goes straight on)
        if row["type"] in CONFIRM_KINDS and (CONFIRM_TOOL in row["attempted"]) != exp.get("confirm_requested", False):
            why.append(f"제품 확인 요청 기대 {exp.get('confirm_requested', False)}")
        missing = set(exp.get("tools_required", [])) - set(row["attempted"])
        extra = set(exp.get("tools_forbidden", [])) & set(row["attempted"])
        if missing:
            why.append(f"빠진 도구 {sorted(missing)}")
        any_of = exp.get("tools_any_of")
        if any_of and not set(any_of) & set(row["attempted"]):
            why.append(f"도구 중 하나 필요 {any_of}")
        detail = row.get("gate_detail") or {}
        reminded = {r["ref"] for r in detail.get("reminded", [])}
        skipped = {r["ref"] for r in detail.get("skipped", [])}
        for ref in exp.get("reminded_includes", []):
            if ref not in reminded:
                why.append(f"알림에 {ref} 없음")
        for ref in exp.get("reminded_excludes", []):
            if ref in reminded:
                why.append(f"알림에 {ref}가 들어감")
        for ref in exp.get("skipped_includes", []):
            if ref not in skipped:
                why.append(f"건너뜀에 {ref} 없음")

        if extra:
            why.append(f"금지 도구 {sorted(extra)}")
    for name, ok in (row.get("state_checks") or {}).items():
        if not ok:
            why.append(f"상태 검사 실패 {name}")
    return not why, why


def _snap(path: Path, trace: Trace, session: Session, clock: str) -> None:
    """State after each event, same format as the web screen's web_states.jsonl, so 기록 보기 shows every step."""
    from .web import views          # views imports this module: import late
    snap = {"n": len(trace.records), "track": session.track_id, "state": views.state_view(session.store, clock)}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snap, ensure_ascii=False, default=str) + "\n")


def run_once(fixture: dict, model, out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    trace = Trace(out_dir / "trace.jsonl")
    rows = []
    states = out_dir / "web_states.jsonl"
    states.unlink(missing_ok=True)
    for track in fixture["tracks"]:
        session = Session(track, fixture["persona"], model, out_dir, trace)
        clock = ((track["events"] or [{}])[0].get("at") or "")[:16]
        _snap(states, trace, session, clock)
        for event in track["events"]:
            clock = (event.get("at") or clock)[:16]
            session.handle(event)
            _snap(states, trace, session, clock)
        while session.pending or session.queued:
            session._resolve(None)
            session.flush()
            _snap(states, trace, session, clock)
        session.finish_day()
        _snap(states, trace, session, clock)
        for row in session.rows:
            if row["type"] != "user_decision" and "state_checks" not in row:
                session._check_state(row)
        rows += session.rows + session.digest_rows(track.get("digests", []))
    for row in rows:
        row["pass"], row["why"] = score(row)
    return rows


def _clean(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in ("config", "before", "seen", "ctx")}


def table(rows: list[dict]) -> str:
    lines = ["| track | event | 기대 | 실제 | 판정 | 도구 호출 | 토큰(in/out) | 이유·사유 |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        exp = r["expect"].get("action") or json.dumps(r["expect"].get("outcome", {}), ensure_ascii=False)
        act = r.get("actual") or json.dumps(r.get("outcome", {}), ensure_ascii=False)
        reason = (r.get("conclusion") or {}).get("reason") or ""
        note = "; ".join(r["why"]) if r["why"] else reason
        lines.append(f"| {r['track']} | {r['event']} | {exp} | {act} | {'PASS' if r['pass'] else 'FAIL'} | "
                     f"{', '.join(r['tools']) or '-'} | {r['tokens']['input']}/{r['tokens']['output']} | "
                     f"{note[:140].replace('|', '/').replace(chr(10), ' ')} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", required=True)
    ap.add_argument("--model", default=None, help="AGENT_MODEL override, e.g. stub or anthropic:claude-haiku-5-5")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    fixture = json.loads(Path(args.replay).read_text(encoding="utf-8"))
    try:
        model = load_model(args.model)
    except MissingKeyError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    label = model_label(model)
    base = Path(args.out) if args.out else ROOT / "runs" / datetime.now().strftime("%Y%m%d_%H%M%S")
    all_runs, total = [], {"input": 0, "output": 0}
    for i in range(args.repeat):
        out = base / f"run{i + 1}" if args.repeat > 1 else base
        rows = run_once(fixture, model, out)
        (out / "meta.json").write_text(json.dumps(
            {"mode": "replay", "model": label, "fixture": Path(args.replay).as_posix(), "persona": fixture["persona"],
             "run": i + 1, "started": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        md = f"# replay {args.replay} — {label} — run {i + 1}\n\n" + table(rows) + "\n"
        (out / "summary.md").write_text(md, encoding="utf-8")
        clean = [_clean(r) for r in rows]
        (out / "summary.json").write_text(json.dumps(clean, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(md)
        for r in rows:
            total["input"] += r["tokens"]["input"]
            total["output"] += r["tokens"]["output"]
        all_runs.append(rows)
    per = {}
    for rows in all_runs:
        for r in rows:
            per.setdefault(f"{r['track']}/{r['event']}", []).append(r["pass"])
    cost = total["input"] * PRICE["input"] + total["output"] * PRICE["output"]
    agg = ["| scenario | pass |", "|---|---|"] + [f"| {k} | {sum(v)}/{len(v)} |" for k, v in per.items()]
    footer = (f"\n모델 {label}, {args.repeat}회. 토큰 in {total['input']:,} / out {total['output']:,}, "
              f"추정 비용 ${cost:.4f} (Haiku 5.5 단가 기준)\n")
    report = "\n".join(agg) + footer
    base.mkdir(parents=True, exist_ok=True)
    (base / "aggregate.md").write_text(report, encoding="utf-8")
    if args.repeat > 1:     # all runs in one file (rows carry "run")
        combined = [{"run": i + 1, **_clean(r)} for i, rows in enumerate(all_runs) for r in rows]
        (base / "summary.json").write_text(json.dumps(combined, ensure_ascii=False, indent=1, default=str),
                                           encoding="utf-8")
    print(report)
    print(f"기록: {base}")
    return 0 if all(all(v) for v in per.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
