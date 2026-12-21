"""Use cases for the module catalog."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.engine.row import Row
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import BinaryExpression

from trace_app.db.base import utc_now
from trace_app.db.models.course import Course, Module
from trace_app.domain.json import JSONObject
from trace_app.domain.names import clean, fold
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.errors import ConflictError, NotFoundError


@dataclass(frozen=True)
class ModuleSummary:
    module: Module
    course_count: int


def list_modules(session: Session, archived: bool = False) -> list[ModuleSummary]:
    """The active modules, or with `archived` the archived ones; sorted by code."""
    is_archived: BinaryExpression[bool] = Module.archived_at.is_not(other=None)
    rows: Sequence[Row[Module, int]] = session.execute(
        statement=select(Module, func.count(expression=Course.id))
        .outerjoin(target=Course, onclause=Course.module_id == Module.id)
        .where(is_archived if archived else ~is_archived)
        .group_by(Module.id)
    ).all()
    summaries: list[ModuleSummary] = [ModuleSummary(module=m, course_count=n) for m, n in rows]
    return sorted(summaries, key=lambda s: fold(text=s.module.code))


def get_module(session: Session, module_id: int) -> Module:
    module: Module | None = session.get(entity=Module, ident=module_id)
    if module is None:
        raise NotFoundError(what="module", id=module_id)
    return module


def get_active_module(session: Session, module_id: int) -> Module:
    """Like `get_module`, for changes and new courses: an archived module is read-only
    (409 `module_archived`)."""
    module: Module = get_module(session, module_id)
    if module.archived_at is not None:
        raise ConflictError(
            code="module_archived",
            message=f"Module {module.code} is archived: unarchive it first",
            ids=[module_id],
        )
    return module


def create_module(session: Session, code: str, name: str | None) -> Module:
    code, name = code.strip(), _clean_name(name)
    _check_code_free(session, code)
    module = Module(code=code, name=name)
    session.add(instance=module)
    audit.record(session, entity=module, action="created", payload={"code": code, "name": name})
    session.commit()
    return module


def edit_module(session: Session, module_id: int, code: str, name: str | None) -> Module:
    module: Module = get_active_module(session, module_id)
    code, name = code.strip(), _clean_name(name)
    old: JSONObject = {"code": module.code, "name": module.name}
    new: JSONObject = {"code": code, "name": name}
    changes: JSONObject = {k: {"from": old[k], "to": v} for k, v in new.items() if old[k] != v}
    if not changes:
        return module
    _check_code_free(session, code, ignore_id=module_id)
    module.code, module.name = code, name
    audit.record(session, entity=module, action="edited", payload=changes)
    session.commit()
    return module


def set_archived(session: Session, module_ids: Sequence[int], archived: bool) -> None:
    """Archive modules, or unarchive them. Modules already in that state stay as they are."""
    for module in get_all(session, model=Module, ids=module_ids, what="module"):
        if archived == (module.archived_at is not None):
            continue
        module.archived_at = utc_now() if archived else None
        audit.record(session, entity=module, action="archived" if archived else "unarchived")
    session.commit()


def delete_modules(session: Session, module_ids: Sequence[int]) -> None:
    """All of them, or none. Only modules no course uses (the database refuses otherwise).
    Archived modules can be deleted too: read-only means they can't be changed."""
    delete_all_or_nothing(
        session,
        rows=get_all(session, model=Module, ids=module_ids, what="module"),
        payload=lambda module: {"code": module.code},
        blocked=lambda ids: ConflictError(
            code="module_in_use", message="Modules used by a course can't be deleted", ids=ids
        ),
    )


def _check_code_free(session: Session, code: str, ignore_id: int | None = None) -> None:
    """Codes are compared ignoring case: "M319" and "m319" are the same module."""
    for other in session.scalars(statement=select(Module)):
        if other.id != ignore_id and fold(text=other.code) == fold(text=code):
            raise ConflictError(code="module_code_taken", message=f"Module {other.code} exists")


def _clean_name(name: str | None) -> str | None:
    """An empty or blank name counts as none."""
    if name is None:
        return None
    return clean(text=name) or None
