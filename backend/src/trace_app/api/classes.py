"""/api/classes: classes and adding students to them."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.students import StudentIn, StudentOut
from trace_app.domain.student_list import ProblemReason
from trace_app.services import classes, students

router = APIRouter(prefix="/classes", tags=["classes"], responses=ERROR_RESPONSES)

ClassName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class ClassIn(BaseModel):
    name: ClassName


class ClassSummaryOut(BaseModel):
    id: int
    name: str
    student_count: int
    """Students who haven't left."""
    created_at: datetime


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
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
    student_number: str | None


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
def list_classes(session: SessionDep) -> list[ClassSummaryOut]:
    return [
        ClassSummaryOut(
            id=s.school_class.id,
            name=s.school_class.name,
            student_count=s.student_count,
            created_at=s.school_class.created_at,
        )
        for s in classes.list_classes(session)
    ]


@router.post(path="", status_code=status.HTTP_201_CREATED)
def create_class(body: ClassIn, session: SessionDep) -> ClassOut:
    return ClassOut.model_validate(classes.create_class(session, name=body.name))


@router.get(path="/{class_id}")
def get_class(class_id: int, session: SessionDep) -> ClassOut:
    return ClassOut.model_validate(classes.get_class(session, class_id))


@router.put(path="/{class_id}")
def rename_class(class_id: int, body: ClassIn, session: SessionDep) -> ClassOut:
    return ClassOut.model_validate(classes.rename_class(session, class_id, name=body.name))


@router.post(path="/{class_id}/students", status_code=status.HTTP_201_CREATED)
def add_student(class_id: int, body: StudentIn, session: SessionDep) -> StudentOut:
    student = students.add_student(
        session,
        class_id,
        last_name=body.last_name,
        first_name=body.first_name,
        student_number=body.student_number,
    )
    return StudentOut.model_validate(student)


@router.post(path="/{class_id}/students/import")
def import_students(class_id: int, body: StudentImportIn, session: SessionDep) -> StudentImportOut:
    result = students.import_students(session, class_id, text=body.text, dry_run=body.dry_run)
    return StudentImportOut(
        students=[ListedStudentOut.model_validate(s) for s in result.plan.students],
        problems=[ListProblemOut.model_validate(p) for p in result.plan.problems],
        created=len(result.created),
    )
