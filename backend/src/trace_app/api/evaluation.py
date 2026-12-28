"""An evaluation exam's own points from the teacher (M9 step 1, spec §4.11)."""

from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Response, UploadFile, status
from pydantic import BaseModel, model_validator

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import AnswerResultOut, answer_out
from trace_app.db.models.evaluation import ReferencePoints
from trace_app.domain.evaluation import Metrics
from trace_app.domain.points import Points
from trace_app.domain.reference_points import ProblemReason
from trace_app.services import evaluation, reference_points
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

    @model_validator(mode="after")
    def _each_student_once(self) -> PointsIn:
        ids: list[int] = [s.student_id for s in self.students]
        if len(ids) != len(set(ids)):
            raise ValueError("each student at most once")
        return self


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


class MetricsOut(BaseModel):
    pairs: int
    """How many answers (or students, for marks) are compared."""
    mean_absolute_difference: float | None
    """Points (marks for marks), None without pairs."""
    within_one_step: float | None
    """0 to 1: within the exercise's point step (half a mark for marks)."""
    bias: float | None
    """Above 0 the AI gives more than the teacher on average."""


class ExerciseEvaluationOut(BaseModel):
    exercise_id: int
    metrics: MetricsOut
    ai_missing: int
    """Answers with points from the teacher but no current AI result (or no copy)."""
    teacher_missing: int
    """Answers with a current AI result but no points from the teacher."""


class StudentMarksOut(BaseModel):
    student_id: int
    teacher_points: Points
    ai_points: Points
    teacher_mark: float
    ai_mark: float
    mark_difference: float


class ComparedAnswerOut(BaseModel):
    answer: AnswerResultOut
    """As on the Grading step: picture parts, the AI's flags, pseudonym and student."""
    exercise_id: int
    teacher_points: Points
    ai_points: Points
    difference: float
    """AI minus teacher."""
    point_step: Points


class EvaluationOut(BaseModel):
    overall: MetricsOut
    exercises: list[ExerciseEvaluationOut]
    students: list[StudentMarksOut]
    """Students with a compared answer for every exercise of their variant."""
    marks: MetricsOut
    incomplete_students: int
    """Students with points from the teacher whose marks can't be compared yet."""
    answers: list[ComparedAnswerOut]
    """Every compared answer, by copy number and exercise."""


def _metrics(found: Metrics) -> MetricsOut:
    def number(value: Decimal | None) -> float | None:
        return float(value) if value is not None else None

    return MetricsOut(
        pairs=found.pairs,
        mean_absolute_difference=number(found.mean_absolute_difference),
        within_one_step=number(found.within_one_step),
        bias=number(found.bias),
    )


@router.get(path="/exams/{exam_id}/evaluation")
def get_evaluation(exam_id: int, session: SessionDep) -> EvaluationOut:
    """The AI's grades next to the teacher's points: per exercise, overall, and the marks per
    student (409 `not_evaluation_exam` for other exams)."""
    found = evaluation.evaluate(session, exam_id)
    return EvaluationOut(
        overall=_metrics(found.overall),
        exercises=[
            ExerciseEvaluationOut(
                exercise_id=e.exercise.id,
                metrics=_metrics(e.metrics),
                ai_missing=e.unmatched["ai_missing"],
                teacher_missing=e.unmatched["teacher_missing"],
            )
            for e in found.exercises
        ],
        students=[
            StudentMarksOut(
                student_id=m.student_id,
                teacher_points=m.teacher_points,
                ai_points=m.ai_points,
                teacher_mark=float(m.teacher_mark),
                ai_mark=float(m.ai_mark),
                mark_difference=float(m.mark_difference),
            )
            for m in found.students
        ],
        marks=_metrics(found.marks),
        incomplete_students=found.incomplete_students,
        answers=[
            ComparedAnswerOut(
                answer=answer_out(c.result),
                exercise_id=c.pair.exercise_id,
                teacher_points=c.pair.teacher,
                ai_points=c.pair.ai,
                difference=float(c.pair.difference),
                point_step=c.pair.point_step,
            )
            for c in found.compared
        ],
    )
