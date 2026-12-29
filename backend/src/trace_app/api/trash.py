"""/api/trash: deleted classes and exams, to restore or to delete for good."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, status
from pydantic import BaseModel

from trace_app.api.common import IdsIn
from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.services import trash
from trace_app.services.trash import TrashedClass, TrashedExam

router = APIRouter(prefix="/trash", tags=["trash"], responses=ERROR_RESPONSES)


class TrashEntryOut(BaseModel):
    id: int
    kind: Literal["class", "exam"]
    name: str
    """The class's name or the exam's title."""
    exam_code: str | None
    course: str | None
    """An exam's: "m319 · INF23a"."""
    deleted_at: datetime
    students: int
    """This and the next three: only for classes."""
    courses: int
    exams: int
    """Those that went along with the class."""
    exams_before: int
    """Those of the class deleted before it: they have entries of their own, and go too when
    the class is deleted for good."""
    copies: int
    """Student copies of the exam, or of all the class's exams."""
    class_entry_id: int | None
    """Set for an exam whose class is in the trash too, to that class's entry: it can only be
    restored with it, or once it's back."""


@router.get(path="")
def list_trash(session: SessionDep) -> list[TrashEntryOut]:
    """The latest deletion first."""
    return [_out(found) for found in trash.list_trash(session)]


@router.post(path="/restore", status_code=status.HTTP_204_NO_CONTENT)
def restore(body: IdsIn, session: SessionDep, data_dir: DataDirDep) -> None:
    """All or none (409 `class_in_trash` for an exam whose class isn't restored with it)."""
    trash.restore(session, data_dir, entry_ids=body.ids)


@router.post(path="/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_for_good(body: IdsIn, session: SessionDep, data_dir: DataDirDep) -> None:
    """Files, grades and history: nothing can bring them back."""
    trash.delete_for_good(session, data_dir, entry_ids=body.ids)


def _out(found: TrashedExam | TrashedClass) -> TrashEntryOut:
    if isinstance(found, TrashedExam):
        course = found.exam.course
        return TrashEntryOut(
            id=found.entry.id,
            kind="exam",
            name=found.exam.title,
            exam_code=found.exam.exam_code,
            course=f"{course.module.code} · {course.school_class.name}",
            deleted_at=found.entry.created_at,
            students=0,
            courses=0,
            exams=0,
            exams_before=0,
            copies=found.copies,
            class_entry_id=found.class_entry_id,
        )
    return TrashEntryOut(
        id=found.entry.id,
        kind="class",
        name=found.school_class.name,
        exam_code=None,
        course=None,
        deleted_at=found.entry.created_at,
        students=found.students,
        courses=found.courses,
        exams=found.exams,
        exams_before=found.exams_before,
        copies=found.copies,
        class_entry_id=None,
    )
