"""The teacher's own points of an evaluation exam (M9 step 1, spec §4.11): a CSV template to
fill in, reading a filled-in file with each row's student, and saving them.

Reading saves nothing: the teacher first checks which student each row went to (the same name
matching as the name reader, so "Anna", "Müller" or a typo still find Anna Müller), fixes the
unsure ones, and then saves. Saving replaces all of the exam's points at once.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from trace_app.db.models.evaluation import ReferencePoints
from trace_app.db.models.exam import Exam
from trace_app.db.models.school_class import Student
from trace_app.domain import name_matching
from trace_app.domain.names import student_key
from trace_app.domain.reference_points import (
    PointsColumn,
    PointsFile,
    decode,
    parse_points_file,
    template,
)
from trace_app.services import audit
from trace_app.services.errors import ConflictError
from trace_app.services.exams import check_course_active, get_exam

MAX_FILE_BYTES: int = 2 * 1024 * 1024
"""A class's points are a few kB; anything far larger isn't such a file."""


@dataclass(frozen=True)
class MatchedRow:
    line: int
    name: str
    points: dict[int, Decimal]
    student_id: int | None
    """TRACE's match; None: no student fits the name (or each fitting one went to another row)."""
    sure: bool


@dataclass(frozen=True)
class ReadFile:
    file: PointsFile
    rows: list[MatchedRow]


def evaluation_exam(session: Session, exam_id: int) -> Exam:
    """The exam, if it's an evaluation exam (409 `not_evaluation_exam` otherwise)."""
    exam: Exam = get_exam(session, exam_id)
    if not exam.is_evaluation:
        raise ConflictError(
            code="not_evaluation_exam",
            message=f"Exam {exam.exam_code} isn't an evaluation exam",
            ids=[exam.id],
        )
    return exam


def columns(exam: Exam) -> list[PointsColumn]:
    """The exam's exercises as the file names them: "1", "2a"; with variants "A 1", "B 1"."""
    variants: bool = exam.mode == "variants"
    return [
        PointsColumn(
            exercise_id=exercise.id,
            heading=f"{form.label} {exercise.label}" if variants else exercise.label,
            form_id=form.id,
            max_points=exercise.max_points,
        )
        for form in exam.forms
        for exercise in form.exercises
    ]


def class_students(exam: Exam) -> list[Student]:
    """Everyone in the exam's class, also those who left since (a past exam may have them),
    sorted by name."""
    return sorted(
        exam.course.school_class.students,
        key=lambda s: student_key(last_name=s.last_name, first_name=s.first_name),
    )


def get_points(session: Session, exam_id: int) -> list[ReferencePoints]:
    evaluation_exam(session, exam_id)
    return list(session.scalars(select(ReferencePoints).where(ReferencePoints.exam_id == exam_id)))


def template_file(session: Session, exam_id: int) -> tuple[str, str]:
    """(file name, CSV text): the class's students (those who left only if they have points)
    with any points already saved, ready to fill in."""
    exam: Exam = evaluation_exam(session, exam_id)
    given: dict[tuple[int, int], Decimal] = {
        (p.student_id, p.exercise_id): p.points for p in get_points(session, exam_id)
    }
    with_points: set[int] = {student_id for student_id, _ in given}
    students: list[Student] = [
        s for s in class_students(exam) if s.left_at is None or s.id in with_points
    ]
    text: str = template(
        columns=columns(exam),
        students=[(s.last_name, s.first_name) for s in students],
        points=given,
        student_ids=[s.id for s in students],
        german=exam.language == "de",
    )
    return f"{exam.exam_code}-points.csv", text


def read_file(session: Session, exam_id: int, raw: bytes) -> ReadFile:
    """The file's rows, each with the student TRACE matched it to. Saves nothing. 409
    `points_file_too_large` for more than `MAX_FILE_BYTES`."""
    exam: Exam = evaluation_exam(session, exam_id)
    if len(raw) > MAX_FILE_BYTES:
        raise ConflictError(code="points_file_too_large", message="The points file is too large")
    parsed: PointsFile = parse_points_file(decode(raw), columns(exam))
    students: list[name_matching.Student] = [
        name_matching.Student(id=s.id, first_name=s.first_name, last_name=s.last_name)
        for s in class_students(exam)
    ]
    suggestions: dict[int, name_matching.Suggestion] = name_matching.suggest(
        readings={row.line: [row.name] for row in parsed.rows}, students=students
    )
    rows: list[MatchedRow] = []
    for row in parsed.rows:
        found: name_matching.Suggestion | None = suggestions.get(row.line)
        rows.append(
            MatchedRow(
                line=row.line,
                name=row.name,
                points=row.points,
                student_id=found.student_id if found else None,
                sure=found.sure if found else False,
            )
        )
    return ReadFile(file=parsed, rows=rows)


def save_points(
    session: Session, exam_id: int, points: Mapping[int, Mapping[int, Decimal]]
) -> list[ReferencePoints]:
    """Replaces all of the exam's points: by student id, their points by exercise id. 409 for
    a student not in the class, an exercise not in the exam, points above its maximum, or a
    student with points in two variants."""
    exam: Exam = evaluation_exam(session, exam_id)
    check_course_active(session, exam)
    by_exercise: dict[int, PointsColumn] = {c.exercise_id: c for c in columns(exam)}
    in_class: set[int] = {s.id for s in exam.course.school_class.students}
    _check(points, by_exercise, in_class)
    session.execute(delete(ReferencePoints).where(ReferencePoints.exam_id == exam.id))
    for student_id, given in points.items():
        for exercise_id, value in given.items():
            session.add(
                ReferencePoints(
                    exam_id=exam.id, exercise_id=exercise_id, student_id=student_id, points=value
                )
            )
    audit.record(
        session,
        entity=exam,
        action="reference_points_saved",
        payload={"students": len(points), "points": sum(len(g) for g in points.values())},
    )
    session.commit()
    return get_points(session, exam_id)


def _check(
    points: Mapping[int, Mapping[int, Decimal]],
    by_exercise: Mapping[int, PointsColumn],
    in_class: set[int],
) -> None:
    strangers: list[int] = [s for s in points if s not in in_class]
    if strangers:
        raise ConflictError(
            code="points_student_not_in_class",
            message="Not a student of the exam's class",
            ids=strangers,
        )
    unknown: list[int] = sorted({e for g in points.values() for e in g if e not in by_exercise})
    if unknown:
        raise ConflictError(
            code="exercise_not_in_exam", message="Not an exercise of this exam", ids=unknown
        )
    too_many: list[int] = sorted(
        {e for g in points.values() for e, v in g.items() if v > by_exercise[e].max_points}
    )
    if too_many:
        raise ConflictError(
            code="points_above_maximum",
            message="More points than the exercise has",
            ids=too_many,
        )
    two_variants: list[int] = [
        s for s, g in points.items() if len({by_exercise[e].form_id for e in g}) > 1
    ]
    if two_variants:
        raise ConflictError(
            code="points_in_two_variants",
            message="A student has points in two variants",
            ids=two_variants,
        )


def delete_points(session: Session, exam_id: int) -> None:
    exam: Exam = evaluation_exam(session, exam_id)
    check_course_active(session, exam)
    session.execute(delete(ReferencePoints).where(ReferencePoints.exam_id == exam.id))
    audit.record(session, entity=exam, action="reference_points_deleted")
    session.commit()
