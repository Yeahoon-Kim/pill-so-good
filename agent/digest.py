"""The opt-in digest ("급하지 않은 알림은 모아서 받기", docs/design.md section 5-7), decided by rules only (no LLM).

Profile `digest = {"on": true, "at": "21:00"}`; absent = off, every notification goes out at once as before.
What is deferred: an approved `notify(level="info")` (a reference note or a schedule explanation after an approval).
What is never deferred: warnings (`notify(level="warning")`), dose reminders, approval cards, refill reminders
(create_refill_reminder), and the answers to what she did herself (records, undo). The approval itself works as always;
only the delivery of the approved info message moves to the digest time.

At the digest time ONE combined message goes out ("오늘의 요약", the queued lines, newest last). Nothing queued → nothing
is sent. In a replay the runner delivers it when the virtual clock reaches the digest time (before handling the first
event at or after it) and at the end of the track.
"""
from __future__ import annotations

from .state import StateStore

TITLE = "오늘의 요약"


def line_text(row: dict) -> str:
    """One queued notification as one line: '12-10 09:20 · <message on one line> / 물어볼 질문: …'."""
    msg = " ".join(str(row["message"]).split())
    q = [" ".join(str(x).split()) for x in row.get("questions") or []]
    return f"{row['queued_at'][5:10]} {row['queued_at'][11:16]} · {msg}" + (f" / 물어볼 질문: {' · '.join(q)}" if q else "")


def message(rows: list[dict]) -> str:
    head = f"{TITLE} · 급하지 않은 안내 {len(rows)}건"
    return head + "\n" + "\n".join(f"{n}. {line_text(r)}" for n, r in enumerate(rows, 1))


def deferred_note(due: str) -> str:
    """What the approval card / feed says for an info message that waits for the digest."""
    return f"요약으로 미룸 ({due[11:16]})"


def deliver(store: StateStore, at: str, upto_due: str | None = None) -> dict | None:
    """Send the waiting lines as one message at `at` (None when nothing waits)."""
    rows = store.digest_deliver(at, upto_due)
    if not rows:
        return None
    return {"at": at[:16], "count": len(rows), "message": message(rows),
            "lines": [{"event_id": r["event_id"], "queued_at": r["queued_at"], "text": line_text(r)} for r in rows]}
