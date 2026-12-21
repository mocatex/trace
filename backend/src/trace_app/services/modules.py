"""Use cases for the module catalog."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.engine.row import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from trace_app.db.models.course import Course, Module
from trace_app.domain.json import JSONObject
from trace_app.domain.names import clean, fold
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError


@dataclass(frozen=True)
class ModuleSummary:
    module: Module
    course_count: int


def list_modules(session: Session) -> list[ModuleSummary]:
    rows: Sequence[Row[Module, int]] = session.execute(
        statement=select(Module, func.count(expression=Course.id))
        .outerjoin(target=Course, onclause=Course.module_id == Module.id)
        .group_by(Module.id)
    ).all()
    summaries: list[ModuleSummary] = [ModuleSummary(module=m, course_count=n) for m, n in rows]
    return sorted(summaries, key=lambda s: fold(text=s.module.code))


def get_module(session: Session, module_id: int) -> Module:
    module: Module | None = session.get(entity=Module, ident=module_id)
    if module is None:
        raise NotFoundError(what="module", id=module_id)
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
    module: Module = get_module(session, module_id)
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


def delete_module(session: Session, module_id: int) -> None:
    """Only while no course uses the module (the database refuses otherwise)."""
    module: Module = get_module(session, module_id)
    audit.record(session, entity=module, action="deleted", payload={"code": module.code})
    session.delete(instance=module)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ConflictError(
            code="module_in_use", message=f"Module {module.code} is used by a course"
        ) from None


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
