"""New in this project (not copied): open the demo DB and look up a drug by name.

The lookup query is the same one the original app uses for `/api/drugs` (LIKE on the permit name, shortest name
first), plus the ingredient rows of each hit so an agent can show what the drug contains.
"""
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "demo.sqlite"


def connect(path: str | Path = DEFAULT_DB) -> sqlite3.Connection:
    """Read-only connection to the demo DB."""
    return sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True)


def find_drug(db: sqlite3.Connection, name: str, limit: int = 15) -> list[dict]:
    """Permitted drugs whose name contains `name`: item_seq, name, ATC code, ingredients. [] for a query under 2 chars."""
    if len(name.strip()) < 2:
        return []
    rows = db.execute("select item_seq, name, atc from drugs where name like ? and status = '정상' "
                      "order by length(name), item_seq limit ?", (f"%{name.strip()}%", limit)).fetchall()
    return [{"item_seq": s, "name": n, "atc": a,
             "ingredients": [i for (i,) in db.execute("select name from drug_ingredients where item_seq = ?", (s,))]}
            for s, n, a in rows]
