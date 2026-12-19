# Pill so good check engine (MIT, see LICENSE in this folder).
"""One call for the whole check: amounts and limits (intake) plus every warning (warnings)."""
import sqlite3

from .intake import check_intake
from .profile import Profile
from .alerts import check_warnings


def check(db: sqlite3.Connection, profile: Profile, products: list[tuple[str, float]]) -> dict:
    """products: (report_no, servings) pairs. The result is plain data, ready for JSON."""
    intake = check_intake(db, profile, products)
    return {**intake, **check_warnings(db, profile, products, intake)}
