"""/api/classes: classes and adding students to them."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from trace_app.api.common import IdsIn
from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.students import StudentIn, StudentOut
from trace_app.db.models.school_class import Student
from trace_app.domain.student_list import ProblemReason
from trace_app.services import classes, students, trash
from trace_app.services.students import ImportResult

router = APIRouter(prefix="/classes", tags=["classes"], responses=ERROR_RESPONSES)

ClassName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class ClassIn(BaseModel):
    name: ClassName


class ClassRefOut(BaseModel):
    """A class as part of something else, e.g. of a course."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    archived_at: datetime | None


class ClassSummaryOut(BaseModel):
    id: int
    name: str
    student_count: int
    """Students who haven't left."""
    course_count: int
    exam_count: int
    created_at: datetime
    archived_at: datetime | None


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    archived_at: datetime | None
    """Set if archived: read-only (changes get 409 `class_archived`) until unarchived."""
    students: list[StudentOut]
    """Sorted by last name; students who left are included (`left_at` set)."""


class StudentImportIn(BaseModel):
    text: Annotated[str, StringConstraints(max_length=50_000)]
    dry_run: bool = True
    """Only show what would happen (preview); nothing is saved."""


class ListedStudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    line: int
    last_name: str
    first_name: str


class ListProblemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    line: int
    text: str
    reason: ProblemReason


class StudentImportOut(BaseModel):
    students: list[ListedStudentOut]
    """Students that are (or, in a dry run, would be) added."""
    problems: list[ListProblemOut]
    """Skipped lines."""
    created: int


@router.get(path="")
def list_classes(session: SessionDep, archived: bool = False) -> list[ClassSummaryOut]:
    """The active classes, or with `?archived=true` the archived ones; sorted by name."""
    return [
        ClassSummaryOut(
            id=s.school_class.id,
            name=s.school_class.name,
            student_count=s.student_count,
            course_count=s.course_count,
            exam_count=s.exam_count,
            created_at=s.school_class.created_at,
            archived_at=s.school_class.archived_at,
        )
        for s in classes.list_classes(session, archived=archived)
    ]


@router.post(path="/archive", status_code=status.HTTP_204_NO_CONTENT)
def archive_classes(body: IdsIn, session: SessionDep) -> None:
    """Archived classes are read-only and hidden from the default class list."""
    classes.set_archived(session, class_ids=body.ids, archived=True)


@router.post(path="/unarchive", status_code=status.HTTP_204_NO_CONTENT)
def unarchive_classes(body: IdsIn, session: SessionDep) -> None:
    classes.set_archived(session, class_ids=body.ids, archived=False)


@router.post(path="/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_classes(body: IdsIn, session: SessionDep, data_dir: DataDirDep) -> None:
    """To the trash, with their students, courses and exams; all or none (409 `exam_busy`
    while TRACE is working on one of the exams)."""
    trash.trash_classes(session, data_dir, class_ids=body.ids)


@router.post(path="", status_code=status.HTTP_201_CREATED)
def create_class(body: ClassIn, session: SessionDep) -> ClassOut:
    return ClassOut.model_validate(obj=classes.create_class(session, name=body.name))


@router.get(path="/{class_id}")
def get_class(class_id: int, session: SessionDep) -> ClassOut:
    return ClassOut.model_validate(obj=classes.get_class(session, class_id))


@router.put(path="/{class_id}")
def rename_class(class_id: int, body: ClassIn, session: SessionDep) -> ClassOut:
    return ClassOut.model_validate(obj=classes.rename_class(session, class_id, name=body.name))


@router.post(path="/{class_id}/students", status_code=status.HTTP_201_CREATED)
def add_student(class_id: int, body: StudentIn, session: SessionDep) -> StudentOut:
    student: Student = students.add_student(
        session,
        class_id,
        last_name=body.last_name,
        first_name=body.first_name,
    )
    return StudentOut.model_validate(obj=student)


@router.post(path="/{class_id}/students/import")
def import_students(class_id: int, body: StudentImportIn, session: SessionDep) -> StudentImportOut:
    result: ImportResult = students.import_students(
        session, class_id, text=body.text, dry_run=body.dry_run
    )
    return StudentImportOut(
        students=[ListedStudentOut.model_validate(obj=s) for s in result.plan.students],
        problems=[ListProblemOut.model_validate(obj=p) for p in result.plan.problems],
        created=len(result.created),
    )
