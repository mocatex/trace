"""An evaluation exam's own points from the teacher (M9 step 1, spec §4.11)."""

from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Response, UploadFile, status
from pydantic import BaseModel

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.db.models.evaluation import ReferencePoints
from trace_app.domain.points import Points
from trace_app.domain.reference_points import ProblemReason
from trace_app.services import reference_points
from trace_app.services.reference_points import MAX_FILE_BYTES, ReadFile

router = APIRouter(tags=["evaluation"], responses=ERROR_RESPONSES)


class StudentPointsOut(BaseModel):
    student_id: int
    points: dict[int, Points]
    """By exercise id; exercises without points are missing."""


class StudentPointsIn(BaseModel):
    student_id: int
    points: dict[int, Points]


class PointsIn(BaseModel):
    students: list[StudentPointsIn]
    """Each student at most once; replaces all of the exam's points."""


class FileRowOut(BaseModel):
    line: int
    name: str
    points: dict[int, Points]
    student_id: int | None
    """TRACE's match: None if no student fits the name."""
    sure: bool


class FileProblemOut(BaseModel):
    line: int
    reason: ProblemReason
    column: str | None
    text: str


class PointsFileOut(BaseModel):
    """What a points file says; nothing is saved yet."""

    rows: list[FileRowOut]
    problems: list[FileProblemOut]
    """Any problem: fix the file and upload it again."""
    ignored: list[str]
    """Columns TRACE doesn't know, e.g. a total."""
    missing: list[str]
    """Exercises the file has no column for."""


def _by_student(rows: list[ReferencePoints]) -> list[StudentPointsOut]:
    found: dict[int, dict[int, Decimal]] = {}
    for row in rows:
        found.setdefault(row.student_id, {})[row.exercise_id] = row.points
    return [StudentPointsOut(student_id=s, points=p) for s, p in found.items()]


@router.get(path="/exams/{exam_id}/reference-points")
def get_points(exam_id: int, session: SessionDep) -> list[StudentPointsOut]:
    """The teacher's points per student (409 `not_evaluation_exam` for other exams)."""
    return _by_student(reference_points.get_points(session, exam_id))


@router.put(path="/exams/{exam_id}/reference-points")
def save_points(exam_id: int, body: PointsIn, session: SessionDep) -> list[StudentPointsOut]:
    """Replaces all of the exam's points. 409 `points_student_not_in_class`, `exercise_not_in_exam`,
    `points_above_maximum`, `points_in_two_variants`."""
    given: dict[int, dict[int, Decimal]] = {s.student_id: dict(s.points) for s in body.students}
    return _by_student(reference_points.save_points(session, exam_id, given))


@router.delete(path="/exams/{exam_id}/reference-points", status_code=status.HTTP_204_NO_CONTENT)
def delete_points(exam_id: int, session: SessionDep) -> None:
    reference_points.delete_points(session, exam_id)


@router.get(
    path="/exams/{exam_id}/reference-points/template",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def points_template(exam_id: int, session: SessionDep) -> Response:
    """A CSV file to fill in: the class's students and a column per exercise, with any points
    already saved."""
    name, text = reference_points.template_file(session, exam_id)
    return Response(
        content=text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.post(path="/exams/{exam_id}/reference-points/file")
def read_points_file(exam_id: int, file: UploadFile, session: SessionDep) -> PointsFileOut:
    """Reads a filled-in points file and matches each row to a student; saves nothing. 409
    `points_file_too_large`."""
    data: bytes = file.file.read(MAX_FILE_BYTES + 1)  # one byte more: enough to tell
    found: ReadFile = reference_points.read_file(session, exam_id, data)
    return PointsFileOut(
        rows=[
            FileRowOut(
                line=r.line, name=r.name, points=r.points, student_id=r.student_id, sure=r.sure
            )
            for r in found.rows
        ],
        problems=[
            FileProblemOut(line=p.line, reason=p.reason, column=p.column, text=p.text)
            for p in found.file.problems
        ],
        ignored=found.file.ignored,
        missing=found.file.missing,
    )
