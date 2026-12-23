"""Small query helpers."""

from sqlalchemy import CursorResult, Update
from sqlalchemy.orm import Session


def rows_changed(session: Session, statement: Update) -> int:
    """Run an UPDATE and return how many rows it changed: 0 when its WHERE matched none, e.g.
    a compare-and-set whose old value was changed by someone else meanwhile."""
    result = session.execute(statement=statement.execution_options(synchronize_session=False))
    if not isinstance(result, CursorResult):
        raise TypeError("An UPDATE gives a CursorResult")
    return result.rowcount
