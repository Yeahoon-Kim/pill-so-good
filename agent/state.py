"""The assistant's own state (separate from the read-only knowledge DB data/demo.sqlite) and the per-run trace.

Tables follow docs/design.md section 6. Step 2 adds intake records, stock (total received − intake records; a missed
record makes the stock "unknown", never a guess), refill registrations and prescription end.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
create table if not exists profile (key text primary key, value text not null);
create table if not exists supplements (
    id integer primary key, report_no text not null unique, slot text, name text not null,
    servings real not null default 1, active integer not null default 1, paused_reason text,
    paused_event text);
create table if not exists prescriptions (
    id integer primary key, event_id text, item_seq text not null, name text not null, match_name text not null,
    atc text, ingredients text, per_dose real, slots text, times text, days integer, start text, end text,
    total_count real, raw_text text, active integer not null default 1, received_at text,
    schedule_before integer);
create table if not exists schedule (
    id integer primary key, kind text not null, ref text not null, name text not null, time text not null,
    label text, version integer not null);
create table if not exists intake_log (
    id integer primary key, kind text not null, ref text not null, taken_at text not null, slot_time text,
    event_id text);
create table if not exists notified (
    key text primary key, atc text not null, supp_hash text not null, kind text not null, status text not null,
    event_id text, detail text, created text not null);
create table if not exists decisions (
    id integer primary key, event_id text, tool text not null, args text, decision text not null, message text,
    by text not null, created text not null);
create table if not exists refills (
    id integer primary key, item_seq text not null, kind text not null, date text, note text, event_id text,
    created text not null);
create table if not exists drafts (id text primary key, event_id text, plan text not null, created text not null);
"""

MEAL_KEYS = {"아침": "breakfast", "점심": "lunch", "저녁": "dinner"}
STOCK_LOW_DAYS = 5          # stock_low fires at this many days of doses left (profile `stock_low_days` overrides)
MISSING_GRACE_H = 6         # a dose slot this many hours past with no record counts as a missing record
VISIT_MARGIN_DAYS = 2       # suggested visit: this many days before the drug runs out
# A course you finish and stop (not refilled): no refill reminder. ≤ this many days, or a systemic
# anti-infective (antibacterial J01, antimycotic J02, antiviral J05), which is taken for a fixed course.
SHORT_COURSE_DAYS = 3
SHORT_COURSE_ATC = ("J01", "J02", "J05")


def short_course_reason(days, atc) -> str | None:
    if atc and str(atc).startswith(SHORT_COURSE_ATC):
        return "항생제·항진균제·항바이러스제는 정해진 기간만 먹고 끝나는 약"
    if days and int(days) <= SHORT_COURSE_DAYS:
        return f"{int(days)}일분 처방(기준 {SHORT_COURSE_DAYS}일 이하)은 다 먹으면 끝나는 약"
    return None


def _norm_in(a: str | None, b: str | None) -> bool:
    return bool(a and b) and re.sub(r"\s+", "", a) in re.sub(r"\s+", "", b)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hhmm(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def minutes(value: str) -> int:
    h, m = value.split(":")
    return int(h) * 60 + int(m)


def slot_to_time(slot: str, life: dict) -> str:
    """'아침 식전' / '저녁 식후' / '공복' / '취침 전' / '08:00' → HH:MM on the person's day."""
    slot = slot.strip()
    if re.fullmatch(r"\d{1,2}:\d{2}", slot):
        return hhmm(minutes(slot))
    if "취침" in slot or "자기 전" in slot:
        return hhmm(minutes(life["bed"]) - 30)
    meal = next((k for k in MEAL_KEYS if k in slot), None)
    if meal is None:
        if "공복" in slot or "기상" in slot:
            return life["wake"]
        meal = "아침"
    base = minutes(life[MEAL_KEYS[meal]])
    if "식전" in slot or "공복" in slot:
        return hhmm(base - 30)
    if "식후" in slot:
        return hhmm(base + 30)
    return hhmm(base)


def match_name_of(drug_name: str) -> str:
    """Brand stem used to recognise the same drug in later prescription texts: '씬지로이드정0.1밀리그램(…)' → '씬지로이드'."""
    stem = re.split(r"[\d(]", drug_name, maxsplit=1)[0]
    stem = re.sub(r"(정|캡슐|연질캡슐|서방정|현탁액|시럽|산|주사|주)$", "", stem.strip())
    return stem or drug_name


class StateStore:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        self.db = sqlite3.connect(self.path, check_same_thread=False)  # tools run in worker threads
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # --- profile ---------------------------------------------------------------------------------------------
    def set_profile(self, **values: Any) -> None:
        for k, v in values.items():
            self.db.execute("insert or replace into profile values (?, ?)", (k, json.dumps(v, ensure_ascii=False)))
        self.db.commit()

    def profile(self) -> dict:
        return {k: json.loads(v) for k, v in self.db.execute("select key, value from profile")}

    def life(self) -> dict:
        return self.profile().get("life", {})

    # --- supplements -----------------------------------------------------------------------------------------
    def add_supplement(self, report_no: str, name: str, slot: str = "", servings: float = 1.0) -> int:
        cur = self.db.execute("insert into supplements (report_no, slot, name, servings) values (?, ?, ?, ?)",
                              (report_no, slot, name, servings))
        self.db.commit()
        return cur.lastrowid

    def supplements(self, active_only: bool = False) -> list[dict]:
        q = "select * from supplements" + (" where active = 1" if active_only else "") + " order by id"
        return [dict(r) for r in self.db.execute(q)]

    def supplement(self, ident: str | int) -> dict | None:
        """By id, report_no, slot or name; also a JSON object with one of those, or a part of the name."""
        if isinstance(ident, str) and ident.strip().startswith("{"):
            try:
                obj = json.loads(ident)
                ident = next(obj[k] for k in ("id", "report_no", "name", "slot") if obj.get(k) not in (None, ""))
            except (ValueError, StopIteration):
                pass
        row = self.db.execute("select * from supplements where id = ? or report_no = ? or slot = ? or name = ?",
                              (ident, str(ident), str(ident), str(ident))).fetchone()
        if not row and str(ident).strip():
            hits = self.db.execute("select * from supplements where instr(name, ?) > 0 or instr(?, slot) > 0",
                                   (str(ident).strip(), str(ident))).fetchall()
            row = hits[0] if len(hits) == 1 else None
        return dict(row) if row else None

    def set_supplement_active(self, sid: int, active: bool, reason: str | None = None, event_id: str | None = None):
        self.db.execute("update supplements set active = ?, paused_reason = ?, paused_event = ? where id = ?",
                        (1 if active else 0, None if active else reason, None if active else event_id, sid))
        self.db.commit()

    def supp_hash(self) -> str:
        """Identity of the active supplement set: a dedupe key part (a new or paused supplement changes it)."""
        nos = sorted(s["report_no"] for s in self.supplements(active_only=True))
        return hashlib.sha1(",".join(nos).encode()).hexdigest()[:10]

    # --- prescriptions ---------------------------------------------------------------------------------------
    def add_prescription(self, *, event_id: str, item_seq: str, name: str, atc: str | None, ingredients: list[str],
                         per_dose: float | None, slots: list[str], days: int | None, start: str | None,
                         raw_text: str, match_name: str | None = None, received_at: str | None = None) -> dict:
        """Records the prescription and puts its dose times into the schedule right away (step 1 only did that after an
        approved update_schedule). `schedule_before` keeps the version to restore when the prescription ends."""
        life = self.life()
        times = [slot_to_time(s, life) for s in slots] if life else []
        end = None
        if start and days:
            end = (date.fromisoformat(start[:10]) + timedelta(days=int(days) - 1)).isoformat()
        total = (per_dose or 1) * len(slots) * days if days and slots else None
        before = self.schedule_version()
        cur = self.db.execute(
            "insert into prescriptions (event_id, item_seq, name, match_name, atc, ingredients, per_dose, slots, times,"
            " days, start, end, total_count, raw_text, received_at, schedule_before)"
            " values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (event_id, item_seq, name, match_name or match_name_of(name), atc, json.dumps(ingredients, ensure_ascii=False),
             per_dose, json.dumps(slots, ensure_ascii=False), json.dumps(times), days, start, end, total, raw_text,
             (received_at or "")[:16] or None, before))
        self.db.commit()
        current = self.schedule()
        have = {(e["kind"], e["ref"], e["time"]) for e in current}
        new = [{"kind": "medicine", "ref": item_seq, "name": name, "time": t, "label": "처방 (고정)"}
               for t in times if ("medicine", item_seq, t) not in have]
        if new:
            self.set_schedule(current + new)
        return self.prescription(cur.lastrowid)

    def end_prescription(self, pid: int) -> dict:
        """Mark ended and take its dose times out of the schedule (unless another active fill of the same drug)."""
        rx = self.prescription(pid)
        self.db.execute("update prescriptions set active = 0 where id = ?", (pid,))
        self.db.commit()
        if not any(r["item_seq"] == rx["item_seq"] for r in self.prescriptions()):
            current = self.schedule()
            kept = [e for e in current if not (e["kind"] == "medicine" and e["ref"] == rx["item_seq"])]
            if len(kept) != len(current):
                self.set_schedule(kept)
        return self.prescription(pid)

    def find_prescription(self, name: str, active_only: bool = True) -> dict | None:
        """Latest prescription whose brand stem, name, item_seq or ATC matches `name` (e.g. '씬지로이드')."""
        key = re.sub(r"\s+", "", name or "")
        if not key:
            return None
        for rx in reversed(self.prescriptions(active_only)):
            if key in (rx["item_seq"], rx["atc"]) or _norm_in(rx["match_name"], key) or _norm_in(key, rx["match_name"]) \
                    or key in re.sub(r"\s+", "", rx["name"]):
                return rx
        return None

    def prescription(self, pid: int) -> dict:
        r = dict(self.db.execute("select * from prescriptions where id = ?", (pid,)).fetchone())
        for k in ("ingredients", "slots", "times"):
            r[k] = json.loads(r[k]) if r[k] else []
        return r

    def prescriptions(self, active_only: bool = True) -> list[dict]:
        q = "select id from prescriptions" + (" where active = 1" if active_only else "") + " order by id"
        return [self.prescription(i) for (i,) in self.db.execute(q)]

    # --- schedule --------------------------------------------------------------------------------------------
    def schedule_version(self) -> int:
        return self.db.execute("select coalesce(max(version), 0) from schedule").fetchone()[0]

    def schedule(self) -> list[dict]:
        v = self.schedule_version()
        return [dict(r) for r in self.db.execute("select kind, ref, name, time, label from schedule where version = ?"
                                                  " order by time, kind, name", (v,))]

    def schedule_at(self, version: int) -> list[dict]:
        return [dict(r) for r in self.db.execute("select kind, ref, name, time, label from schedule where version = ?"
                                                  " order by time, kind, name", (version,))]

    def set_schedule(self, entries: list[dict]) -> int:
        """entries: {kind: 'supplement'|'medicine', ref, name, time, label}. Writes a new version (history stays)."""
        v = self.schedule_version() + 1
        self.db.executemany("insert into schedule (kind, ref, name, time, label, version) values (?,?,?,?,?,?)",
                            [(e["kind"], e["ref"], e["name"], e["time"], e.get("label", ""), v) for e in entries])
        self.db.commit()
        return v

    def supplement_times(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for e in self.schedule():
            if e["kind"] == "supplement":
                out.setdefault(e["ref"], []).append(e["time"])
        return out

    # --- drafts ----------------------------------------------------------------------------------------------
    def save_draft(self, draft_id: str, event_id: str, plan: dict) -> None:
        self.db.execute("insert or replace into drafts values (?,?,?,?)",
                        (draft_id, event_id, json.dumps(plan, ensure_ascii=False), now_iso()))
        self.db.commit()

    def draft(self, draft_id: str) -> dict | None:
        row = self.db.execute("select plan from drafts where id = ?", (draft_id,)).fetchone()
        return json.loads(row[0]) if row else None

    # --- notified / decisions --------------------------------------------------------------------------------
    def mark(self, atc: str, kind: str, status: str, event_id: str | None, detail: Any = None) -> str:
        """Record that (drug ATC × current supplement set × kind) was handled. kind: schedule|pause|notify|checked."""
        h = self.supp_hash()
        key = f"{atc}|{h}|{kind}"
        self.db.execute("insert or replace into notified values (?,?,?,?,?,?,?,?)",
                        (key, atc, h, kind, status, event_id, json.dumps(detail, ensure_ascii=False), now_iso()))
        self.db.commit()
        return key

    def handled(self, atc: str, supp_hash: str | None = None) -> list[dict]:
        h = supp_hash or self.supp_hash()
        return [dict(r) for r in self.db.execute("select key, kind, status, event_id, detail from notified"
                                                  " where atc = ? and supp_hash = ? order by created", (atc, h))]

    def notified_rows(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("select * from notified order by created")]

    def record_decision(self, event_id: str | None, tool: str, args: dict, decision: str, message: str | None,
                        by: str) -> None:
        self.db.execute("insert into decisions (event_id, tool, args, decision, message, by, created)"
                        " values (?,?,?,?,?,?,?)",
                        (event_id, tool, json.dumps(args, ensure_ascii=False), decision, message, by, now_iso()))
        self.db.commit()

    def decisions(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("select * from decisions order by id")]

    # --- intake and stock (step 2) ----------------------------------------------------------------------------
    def log_intake(self, kind: str, ref: str, taken_at: str, slot_time: str | None = None,
                   event_id: str | None = None) -> None:
        self.db.execute("insert into intake_log (kind, ref, taken_at, slot_time, event_id) values (?,?,?,?,?)",
                        (kind, ref, taken_at, slot_time, event_id))
        self.db.commit()

    def intake_for(self, ref: str, slot_time: str) -> dict | None:
        row = self.db.execute("select * from intake_log where ref = ? and slot_time = ?", (ref, slot_time)).fetchone()
        return dict(row) if row else None

    def intakes(self, ref: str | None = None) -> list[dict]:
        q, args = "select * from intake_log", ()
        if ref:
            q, args = q + " where ref = ?", (ref,)
        return [dict(r) for r in self.db.execute(q + " order by id", args)]

    def stock(self, item_seq: str, now: str) -> dict | None:
        """Remaining count of an active drug = total received (all active fills) − intake records.

        Any past dose slot (older than MISSING_GRACE_H) with no record makes the count "unknown": we do not guess
        whether the dose was taken. `remaining_max` is what the records alone allow (an upper bound).
        """
        rxs = [rx for rx in self.prescriptions() if rx["item_seq"] == item_seq]
        if not rxs:
            return None
        now = now[:16]
        cutoff = (datetime.fromisoformat(now) - timedelta(hours=MISSING_GRACE_H)).isoformat(timespec="minutes")
        per_dose = float(rxs[-1]["per_dose"] or 1)
        times = sorted(rxs[-1]["times"])
        total = sum(float(rx["total_count"] or 0) for rx in rxs)
        records = self.intakes(item_seq)
        taken_slots = {r["slot_time"] for r in records}
        due = set()
        for rx in rxs:
            if not rx["start"]:
                continue
            day, last = date.fromisoformat(rx["start"][:10]), date.fromisoformat((rx["end"] or now)[:10])
            while day <= last:
                for t in rx["times"]:
                    slot = f"{day.isoformat()}T{t}"
                    if (not rx["received_at"] or slot >= rx["received_at"]) and slot <= cutoff:
                        due.add(slot)
                day += timedelta(days=1)
        missing = sorted(due - taken_slots)
        remaining_max = total - len(records) * per_dose
        # A drug filled more than once is one the user keeps taking, whatever the length of each fill.
        short = short_course_reason(rxs[-1]["days"], rxs[-1]["atc"])
        if sum(1 for rx in self.prescriptions(active_only=False) if rx["item_seq"] == item_seq) > 1:
            short = None
        out = {"item_seq": item_seq, "name": rxs[-1]["name"], "atc": rxs[-1]["atc"], "total_received": total,
               "short_course": short,
               "intake_records": len(records), "per_dose": per_dose, "times": times, "missing_records": missing,
               "remaining_max": remaining_max, "threshold_days": self.stock_threshold()}
        if missing:
            return {**out, "status": "unknown", "remaining": None, "days_left": None, "last_dose_on": None,
                    "runs_out_on": None, "visit_by": None,
                    "note": f"복용 기록이 없는 회차 {len(missing)}개({', '.join(missing[:3])}): 남은 개수를 추정하지 않음(모름)"}
        doses = int(remaining_max // per_dose)
        last_dose, runs_out, day = None, None, date.fromisoformat(now[:10])
        while runs_out is None:
            for t in times:
                slot = f"{day.isoformat()}T{t}"
                if slot <= now or slot in taken_slots:
                    continue
                if doses > 0:
                    doses, last_dose = doses - 1, day
                else:
                    runs_out = day
                    break
            day += timedelta(days=1)
        visit_by = max(runs_out - timedelta(days=VISIT_MARGIN_DAYS), date.fromisoformat(now[:10]))
        return {**out, "status": "known", "remaining": remaining_max,
                "days_left": round(remaining_max / (per_dose * max(len(times), 1)), 2),
                "last_dose_on": last_dose.isoformat() if last_dose else None, "runs_out_on": runs_out.isoformat(),
                "visit_by": visit_by.isoformat()}

    def stock_threshold(self) -> float:
        return float(self.profile().get("stock_low_days", STOCK_LOW_DAYS))

    # --- refills ---------------------------------------------------------------------------------------------
    def add_refill(self, item_seq: str, kind: str, date_: str | None, note: str, event_id: str | None) -> int:
        """kind: appointment (user registered a visit/refill) | reminder (the assistant's approved refill reminder)."""
        cur = self.db.execute("insert into refills (item_seq, kind, date, note, event_id, created) values (?,?,?,?,?,?)",
                              (item_seq, kind, date_, note, event_id, now_iso()))
        self.db.commit()
        return cur.lastrowid

    def refills(self, item_seq: str | None = None) -> list[dict]:
        q, args = "select * from refills", ()
        if item_seq:
            q, args = q + " where item_seq = ?", (item_seq,)
        return [dict(r) for r in self.db.execute(q + " order by id", args)]

    def mark_key(self, key: str, atc: str, kind: str, status: str, event_id: str | None, detail: Any = None) -> None:
        self.db.execute("insert or replace into notified values (?,?,?,?,?,?,?,?)",
                        (key, atc or "", "-", kind, status, event_id, json.dumps(detail, ensure_ascii=False), now_iso()))
        self.db.commit()

    def has_key(self, key: str) -> bool:
        return self.db.execute("select 1 from notified where key = ?", (key,)).fetchone() is not None

    def snapshot(self) -> dict:
        return {"profile": self.profile(), "supplements": self.supplements(), "prescriptions": self.prescriptions(),
                "schedule": self.schedule(), "notified": self.notified_rows(), "decisions": self.decisions(),
                "intake": self.intakes(), "refills": self.refills()}


class Trace:
    """Append-only JSONL: one line per step (event in, gate verdict, tool call, interrupt, decision, final action)."""

    def __init__(self, path: str | Path | None):
        self.path = Path(path) if path else None
        self.records: list[dict] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, type_: str, **data: Any) -> dict:
        rec = {"ts": now_iso(), "type": type_, **data}
        self.records.append(rec)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        return rec
