"""/api/modules: the module catalog."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from trace_app.api.common import IdsIn
from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.services import modules

router = APIRouter(prefix="/modules", tags=["modules"], responses=ERROR_RESPONSES)

ModuleCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=20, pattern=r"^[A-Za-z0-9._-]+$"
    ),
]
"""Short and without spaces, e.g. "m319": it ends up in exam codes and file names."""
ModuleName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ModuleIn(BaseModel):
    code: ModuleCode
    name: ModuleName | None = None
    """Optional; an empty name counts as none."""


class ModuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str | None
    archived_at: datetime | None
    """Set if archived: read-only (changes get 409 `module_archived`) and not available for
    new courses, until unarchived. Its existing courses stay."""


class ModuleSummaryOut(ModuleOut):
    course_count: int
    """Courses using the module; it can only be deleted while this is 0."""


@router.get(path="")
def list_modules(session: SessionDep, archived: bool = False) -> list[ModuleSummaryOut]:
    """The active modules, or with `?archived=true` the archived ones; sorted by code."""
    return [
        ModuleSummaryOut(
            id=s.module.id,
            code=s.module.code,
            name=s.module.name,
            archived_at=s.module.archived_at,
            course_count=s.course_count,
        )
        for s in modules.list_modules(session, archived=archived)
    ]


@router.get(path="/{module_id}")
def get_module(module_id: int, session: SessionDep) -> ModuleOut:
    return ModuleOut.model_validate(obj=modules.get_module(session, module_id))


@router.post(path="", status_code=status.HTTP_201_CREATED)
def create_module(body: ModuleIn, session: SessionDep) -> ModuleOut:
    """409 `module_code_taken` if the code exists (ignoring case)."""
    return ModuleOut.model_validate(
        obj=modules.create_module(session, code=body.code, name=body.name)
    )


@router.put(path="/{module_id}")
def edit_module(module_id: int, body: ModuleIn, session: SessionDep) -> ModuleOut:
    """409 `module_archived` if archived, `module_code_taken` if the new code exists."""
    return ModuleOut.model_validate(
        obj=modules.edit_module(session, module_id, code=body.code, name=body.name)
    )


@router.post(path="/archive", status_code=status.HTTP_204_NO_CONTENT)
def archive_modules(body: IdsIn, session: SessionDep) -> None:
    """E.g. when the module plan changes. Modules already archived are skipped."""
    modules.set_archived(session, module_ids=body.ids, archived=True)


@router.post(path="/unarchive", status_code=status.HTTP_204_NO_CONTENT)
def unarchive_modules(body: IdsIn, session: SessionDep) -> None:
    modules.set_archived(session, module_ids=body.ids, archived=False)


@router.post(path="/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_modules(body: IdsIn, session: SessionDep) -> None:
    """All or none: 409 `module_in_use` (with their `ids`) if a course uses any of them."""
    modules.delete_modules(session, module_ids=body.ids)
