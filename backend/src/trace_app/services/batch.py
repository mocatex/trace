"""Helpers for actions on several rows at once: all of them, or none (one transaction)."""

from collections.abc import Callable, Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from trace_app.db.base import Archivable, Base, utc_now
from trace_app.domain.json import JSONObject
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError


def get_all[M: Base](session: Session, model: type[M], ids: Sequence[int], what: str) -> list[M]:
    """The rows with these ids, in the given order and without duplicates.

    Raises NotFoundError for the first id that doesn't exist.
    """
    found: dict[int, M] = {
        row.id: row for row in session.scalars(statement=select(model).where(model.id.in_(ids)))
    }
    for id_ in ids:
        if id_ not in found:
            raise NotFoundError(what=what, id=id_)
    return [found[id_] for id_ in dict.fromkeys(ids)]


def delete_all_or_nothing[M: Base](
    session: Session,
    rows: Sequence[M],
    payload: Callable[[M], JSONObject],
    blocked: Callable[[list[int]], ConflictError],
) -> None:
    """Delete every row with an audit event each, and commit; or delete none.

    The database refuses to delete a row that other rows still refer to (e.g. a student
    with exam data). Each row is tried in its own savepoint, so all such rows are found,
    not only the first; then everything is rolled back and `blocked(ids)` is raised.
    """
    refused: list[int] = []
    for row in rows:
        row_id: int = row.id
        try:
            with session.begin_nested():  # a savepoint: undone alone if this row is refused
                session.delete(instance=row)
                session.flush()
        except IntegrityError:
            refused.append(row_id)
            continue
        audit.record(session, entity=row, action="deleted", payload=payload(row))
    if refused:
        session.rollback()
        raise blocked(refused)
    session.commit()


def set_archived[M: Archivable](session: Session, rows: Sequence[M], archived: bool) -> None:
    """Archive the rows, or unarchive them, with an audit event each, and commit. Rows that
    are in that state already stay as they are (and get no event)."""
    for row in rows:
        if archived == (row.archived_at is not None):
            continue
        row.archived_at = utc_now() if archived else None
        audit.record(session, entity=row, action="archived" if archived else "unarchived")
    session.commit()
