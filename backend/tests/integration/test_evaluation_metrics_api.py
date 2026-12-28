"""The AI's grades of an evaluation exam next to the teacher's points (M9 step 2): which
answers are compared, and the numbers the endpoint gives."""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import exam_with_scans_started
from tests.integration.test_grading import always, start
from tests.integration.test_pseudonymization import Ready
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.scan import Submission
from trace_app.domain.marks import SwissScale
from trace_app.jobs.grade_answers import GradeAnswers
from trace_app.jobs.handler import JobContext
from trace_app.jobs.worker import JobWorker
from trace_app.services import grading
from trace_app.storage.data_dir import DataDir

type Json = Any


@pytest.fixture
def graded(
    client: TestClient,
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
    sessions: Any,  # noqa: ANN401 -- sessionmaker
    data_dir: DataDir,
) -> Ready:
    """An evaluation exam (2 exercises of 4 points, 3 copies, a 4th student absent), graded by
    the fake grader."""
    ready = Ready(client, scan_sets, run_jobs)
    ready.make_ready()
    exam: Json = client.get(url=f"/api/exams/{ready.id}").json()
    fields = ("title", "exam_date", "language", "exam_code", "settings", "grade_scale")
    body: Json = {k: exam[k] for k in fields} | {"is_evaluation": True}
    assert client.put(url=f"/api/exams/{ready.id}", json=body).status_code == 200
    assert ready.confirm().status_code == 200
    assert start(client, ready.id).status_code == 201
    worker = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=data_dir, grader=always("ok")),
        handlers={grading.GRADE_JOB: GradeAnswers()},
    )
    while worker.run_next():
        pass
    return ready


def ai_points(session: Session) -> dict[tuple[int, int], Decimal]:
    """(student, exercise) → the AI's points."""
    rows = session.execute(
        select(Submission.student_id, AnswerSheet.exercise_id, AIGrade.points)
        .join(AnswerSheet, AnswerSheet.submission_id == Submission.id)
        .join(AIGrade, AIGrade.answer_sheet_id == AnswerSheet.id)
    ).all()
    session.rollback()  # every transaction holds SQLite's write lock (BEGIN IMMEDIATE)
    return {(s, e): p for s, e, p in rows if s is not None and p is not None}


def test_the_ai_next_to_the_teacher(client: TestClient, graded: Ready, session: Session) -> None:
    ai: dict[tuple[int, int], Decimal] = ai_points(session)
    assert len(ai) == 6  # 3 copies, 2 exercises each
    first, second = graded.exercises
    one, two, three, absent = graded.students
    # The teacher agrees everywhere but one answer (1 point apart), gave student 3 nothing for
    # exercise 2, and gave the absent student points for exercise 1.
    teacher: dict[tuple[int, int], Decimal] = dict(ai)
    off: Decimal = Decimal(1) if ai[one, first] >= 1 else Decimal(-1)  # stays within 0..max
    teacher[one, first] = ai[one, first] - off
    del teacher[three, second]
    teacher[absent, first] = Decimal(2)
    students: dict[int, dict[int, float]] = {}
    for (student, exercise), points in teacher.items():
        students.setdefault(student, {})[exercise] = float(points)
    saved = client.put(
        url=f"/api/exams/{graded.id}/reference-points",
        json={"students": [{"student_id": s, "points": p} for s, p in students.items()]},
    )
    assert saved.status_code == 200, saved.json()

    found: Json = client.get(url=f"/api/exams/{graded.id}/evaluation").json()
    # 5 compared answers, one 1 point off (more than the 0.5 step): 1 / 5 = 0.2.
    assert found["overall"] == {
        "pairs": 5,
        "mean_absolute_difference": 0.2,
        "within_one_step": 0.8,
        "bias": float(off) / 5,
    }
    answers: list[Json] = found["answers"]
    assert [(a["answer"]["copy_number"], a["exercise_id"]) for a in answers] == sorted(
        (a["answer"]["copy_number"], a["exercise_id"]) for a in answers
    )
    [missed] = [a for a in answers if a["difference"] != 0]
    assert missed["answer"]["student"]["id"] == one
    assert (missed["exercise_id"], missed["difference"]) == (first, float(off))
    assert missed["answer"]["parts"]  # its picture, as on the Grading step
    by_exercise: dict[int, Json] = {e["exercise_id"]: e for e in found["exercises"]}
    assert by_exercise[first]["metrics"]["pairs"] == 3
    assert by_exercise[first]["ai_missing"] == 1  # the absent student
    assert by_exercise[second]["teacher_missing"] == 1  # student 3
    assert by_exercise[second]["metrics"]["mean_absolute_difference"] == 0.0

    scale = SwissScale(points_for_top_mark=Decimal(8))
    marks: dict[int, Json] = {m["student_id"]: m for m in found["students"]}
    assert set(marks) == {one, two}  # student 3 misses an exercise, the absent one both
    assert found["incomplete_students"] == 2
    teacher_total: Decimal = teacher[one, first] + teacher[one, second]
    ai_total: Decimal = ai[one, first] + ai[one, second]
    assert marks[one]["teacher_mark"] == float(scale.mark(teacher_total))
    assert marks[one]["ai_mark"] == float(scale.mark(ai_total))
    assert marks[two]["mark_difference"] == 0.0
    assert found["marks"]["pairs"] == 2


def test_only_for_evaluation_exams(client: TestClient) -> None:
    normal: int = exam_with_scans_started(client, students=1)
    found = client.get(url=f"/api/exams/{normal}/evaluation")
    assert (found.status_code, found.json()["code"]) == (409, "not_evaluation_exam")
    assert client.get(url="/api/exams/999/evaluation").status_code == 404
