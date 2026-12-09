"""The assistant's own state (separate from the read-only knowledge DB data/demo.sqlite) and the per-run trace.

Tables follow docs/design.md section 6. Steps 2 and 3 (dose_due / dose_taken / stock / prescription end) add rows
to `intake_log` and read `prescriptions.total_count`; the columns are here already so those steps only add code.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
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
    total_count real, raw_text text, active integer not null default 1);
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
create table if not exists drafts (id text primary key, event_id text, plan text not null, created text not null);
"""

MEAL_KEYS = {"아침": "breakfast", "점심": "lunch", "저녁": "dinner"}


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
                         raw_text: str, match_name: str | None = None) -> dict:
        life = self.life()
        times = [slot_to_time(s, life) for s in slots] if life else []
        end = None
        if start and days:
            from datetime import date, timedelta
            end = (date.fromisoformat(start[:10]) + timedelta(days=int(days) - 1)).isoformat()
        total = (per_dose or 1) * len(slots) * days if days and slots else None
        cur = self.db.execute(
            "insert into prescriptions (event_id, item_seq, name, match_name, atc, ingredients, per_dose, slots, times,"
            " days, start, end, total_count, raw_text) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (event_id, item_seq, name, match_name or match_name_of(name), atc, json.dumps(ingredients, ensure_ascii=False),
             per_dose, json.dumps(slots, ensure_ascii=False), json.dumps(times), days, start, end, total, raw_text))
        self.db.commit()
        return self.prescription(cur.lastrowid)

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

    # --- intake (step 2 stub) --------------------------------------------------------------------------------
    def log_intake(self, kind: str, ref: str, taken_at: str, slot_time: str | None = None,
                   event_id: str | None = None) -> None:
        self.db.execute("insert into intake_log (kind, ref, taken_at, slot_time, event_id) values (?,?,?,?,?)",
                        (kind, ref, taken_at, slot_time, event_id))
        self.db.commit()

    def snapshot(self) -> dict:
        return {"profile": self.profile(), "supplements": self.supplements(), "prescriptions": self.prescriptions(),
                "schedule": self.schedule(), "notified": self.notified_rows(), "decisions": self.decisions()}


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
