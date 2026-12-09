"""Replay a scenario file: events in order, approvals from the file (a simulated user), trace + summary per run.

    uv run python -m agent.run --replay fixtures/scenario_step1.json [--model stub|anthropic:claude-haiku-5-5] [--repeat 3]

Writes runs/<timestamp>/trace.jsonl (one line per step), state_<track>.db, summary.md and summary.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from . import gate
from .graph import build_agent, load_model, model_label
from .state import StateStore, Trace, minutes
from .tools import Context, open_kb

ROOT = Path(__file__).resolve().parents[1]
PRICE = {"input": 0.10 / 1e6, "output": 0.50 / 1e6}     # Haiku 5.5, USD per token
SCHEDULE_KIND = {"update_schedule": "schedule", "pause_supplement": "pause", "resume_supplement": "resume",
                 "notify": "notify"}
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
    raise ValueError(f"unknown state check {name}")


def _acted(store: StateStore) -> list:
    return sorted((r["key"], r["status"]) for r in store.notified_rows() if r["kind"] != "checked")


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
        self._setup(persona, track.get("profile", {}))

    def _setup(self, persona: dict, overrides: dict) -> None:
        s = self.store
        s.set_profile(age=persona["age"], sex=persona["sex"], life=persona["life"],
                      notify_level=overrides.get("notify_level", persona["notify_level"]))
        names = dict(self.kb.execute("select report_no, name from products"))
        for sup in persona["supplements"]:
            s.add_supplement(sup["report_no"], names[sup["report_no"]], sup["slot"])
        s.set_schedule([{"kind": "supplement", "ref": no, "name": names[no], "time": t, "label": "기존 습관"}
                        for no, ts in persona["schedule"].items() for t in ts])

    # --- event loop ------------------------------------------------------------------------------------------
    def handle(self, event: dict) -> None:
        if event["type"] == "user_decision":
            self._decide(event)
            return
        if self.pending:
            self._resolve(None)          # no answer came: hold (reject) before the next event
        before = {"acted": _acted(self.store)}
        self.trace.log("event", track=self.track_id, event=event)
        verdict = gate.decide(event, self.store)
        self.trace.log("gate", track=self.track_id, event_id=event["id"], route=verdict.route, reason=verdict.reason,
                       detail=verdict.detail)
        row = {"track": self.track_id, "event": event["id"], "type": event["type"], "expect": event.get("expect", {}),
               "before": before, "gate": verdict.route, "gate_reason": verdict.reason, "tools": [], "attempted": [],
               "tokens": {"input": 0, "output": 0}, "conclusion": None, "policy_rejects": []}
        self.rows.append(row)
        if verdict.route == "skip":
            row["conclusion"] = {"action": "skip", "reason": verdict.reason}
            self._finish(row)
            return
        self.ctx.start_event(event["id"])
        config = {"configurable": {"thread_id": f"{self.track_id}-{event['id']}"}, "recursion_limit": 60,
                  "tags": ["replay", self.track_id, event["id"]],
                  "metadata": {"track": self.track_id, "event_id": event["id"], "event_type": event["type"]}}
        message = (f"[이벤트 {event['id']}] 종류: 새 처방(prescription_added), 시각: {event.get('at', '')}\n"
                   f"처방 문자:\n{event.get('text', '')}")
        row["config"], row["seen"] = config, 0
        result = self.agent.invoke({"messages": [{"role": "user", "content": message}]}, config)
        self._after_invoke(row, result)

    def _after_invoke(self, row: dict, result: dict) -> None:
        self._log_messages(row)
        interrupts = result.get("__interrupt__") or []
        if not interrupts:
            self._finish(row)
            return
        request = interrupts[0].value
        actions = request["action_requests"]
        row["attempted"] += [a["name"] for a in actions]
        policy = [None if (self.ctx.has_specific_conflict() or a["name"] == "resume_supplement")
                  else "정책: 이 이벤트에서 확인된 약 관련 충돌이 없어 외부 행동을 막음" for a in actions]
        self.trace.log("interrupt", track=self.track_id, event_id=row["event"], actions=actions, policy=policy)
        self.pending = {"row": row, "actions": actions, "policy": policy}
        if all(policy):
            self._resolve(None)

    def _decide(self, event: dict) -> None:
        self.trace.log("event", track=self.track_id, event=event)
        row = {"track": self.track_id, "event": event["id"], "type": event["type"], "expect": event.get("expect", {}),
               "before": {"acted": _acted(self.store)}, "gate": "-", "outcome": {}, "tools": [], "attempted": [],
               "tokens": {"input": 0, "output": 0}, "conclusion": None, "policy_rejects": []}
        self.rows.append(row)
        if not self.pending:
            row["conclusion"] = {"action": "none", "reason": "승인할 제안 없음"}
            self._check_state(row)
            return
        self._resolve(event, row)
        self._check_state(row)

    def _resolve(self, event: dict | None, decision_row: dict | None = None) -> None:
        """Answer the pending interrupt(s): policy rejects first, then the simulated user's choice (or 'hold')."""
        for _ in range(6):
            if not self.pending:
                return
            p, origin = self.pending, self.pending["row"]
            self.ctx.event_id = origin["event"]
            decisions = []
            for action, policy in zip(p["actions"], p["policy"]):
                if policy:
                    choice, msg, by = "reject", policy, "policy"
                    origin["policy_rejects"].append(action["name"])
                elif event is None:
                    choice, msg, by = "reject", "사용자 응답 없음: 보류", "system"
                else:
                    mapping = event["decisions"]
                    choice = mapping.get(action["name"], mapping.get("*", "reject"))
                    msg, by = (event.get("reject_message") if choice == "reject" else None), "user"
                decisions.append({"type": choice, **({"message": msg} if choice == "reject" and msg else {})})
                self.store.record_decision(origin["event"], action["name"], action["args"], choice, msg, by)
                if choice == "reject":
                    for atc in self.ctx.checked:
                        self.store.mark(atc, SCHEDULE_KIND[action["name"]], "rejected", origin["event"],
                                        {"by": by, "message": msg})
                if decision_row is not None:
                    decision_row["outcome"][action["name"]] = choice
                self.trace.log("decision", track=self.track_id, event_id=origin["event"],
                               decided_by_event=event["id"] if event else None, tool=action["name"],
                               args=action["args"], decision=choice, message=msg, by=by)
            self.pending = None
            result = self.agent.invoke(Command(resume={"decisions": decisions}), origin["config"])
            self._after_invoke(origin, result)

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
                               content=str(m.content)[:4000])
        row["seen"] = len(msgs)

    def _finish(self, row: dict) -> None:
        if row["gate"] == "agent":
            row["conclusion"] = self.ctx.conclusion or {"action": None, "reason": "conclude 호출 없음"}
        attempted = set(row["attempted"])
        if row["gate"] == "skip":
            actual = "skip"
        elif attempted & {"update_schedule", "pause_supplement", "resume_supplement"}:
            actual = "propose"
        elif "notify" in attempted:
            actual = "notify"
        else:
            actual = "silent"
        row["actual"] = actual
        self.trace.log("final", track=self.track_id, event_id=row["event"], action=actual,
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
    if row["type"] == "user_decision":
        for tool, want in exp.get("outcome", {}).items():
            if row.get("outcome", {}).get(tool) != want:
                why.append(f"{tool}: 기대 {want}, 실제 {row.get('outcome', {}).get(tool)}")
    else:
        if row.get("actual") != exp.get("action"):
            why.append(f"행동 기대 {exp.get('action')}, 실제 {row.get('actual')}")
        if "approval_requested" in exp and bool(row["attempted"]) != exp["approval_requested"]:
            why.append(f"승인 요청 기대 {exp['approval_requested']}")
        missing = set(exp.get("tools_required", [])) - set(row["attempted"])
        extra = set(exp.get("tools_forbidden", [])) & set(row["attempted"])
        if missing:
            why.append(f"빠진 도구 {sorted(missing)}")
        if extra:
            why.append(f"금지 도구 {sorted(extra)}")
    for name, ok in (row.get("state_checks") or {}).items():
        if not ok:
            why.append(f"상태 검사 실패 {name}")
    return not why, why


def run_once(fixture: dict, model, out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    trace = Trace(out_dir / "trace.jsonl")
    rows = []
    for track in fixture["tracks"]:
        session = Session(track, fixture["persona"], model, out_dir, trace)
        for event in track["events"]:
            session.handle(event)
        if session.pending:
            session._resolve(None)
        for row in session.rows:
            if row["type"] != "user_decision" and "state_checks" not in row:
                session._check_state(row)
        rows += session.rows
    for row in rows:
        row["pass"], row["why"] = score(row)
    return rows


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
    model = load_model(args.model)
    label = model_label(model)
    base = Path(args.out) if args.out else ROOT / "runs" / datetime.now().strftime("%Y%m%d_%H%M%S")
    all_runs, total = [], {"input": 0, "output": 0}
    for i in range(args.repeat):
        out = base / f"run{i + 1}" if args.repeat > 1 else base
        rows = run_once(fixture, model, out)
        md = f"# replay {args.replay} — {label} — run {i + 1}\n\n" + table(rows) + "\n"
        (out / "summary.md").write_text(md, encoding="utf-8")
        clean = [{k: v for k, v in r.items() if k not in ("config", "before", "seen")} for r in rows]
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
    print(report)
    print(f"기록: {base}")
    return 0 if all(all(v) for v in per.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
