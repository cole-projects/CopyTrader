"""Sequential close numbers for live and paper lots."""

from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session


def assign_close_number(db: Session, position) -> int:
    """Set and return the next close_number for this lot's table.

    Live Position rows and PaperPosition rows keep separate sequences.
    Already-numbered rows are left alone. Numbers assigned earlier in the
    same uncommitted session are counted so batch closes stay sequential.
    """
    existing = getattr(position, "close_number", None)
    if existing is not None:
        return int(existing)

    model = position.__class__
    db_max = db.query(func.max(model.close_number)).scalar() or 0
    session_max = 0
    for obj in list(db.new) + list(db.dirty):
        if isinstance(obj, model) and getattr(obj, "close_number", None) is not None:
            session_max = max(session_max, int(obj.close_number))
    number = max(int(db_max), session_max) + 1
    position.close_number = number
    return number
