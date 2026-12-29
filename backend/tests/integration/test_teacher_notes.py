"""Re-run with context (M10 step 3): the teacher's note on an answer, and grading it again right
away. The note never names a student, goes into every later grading of the answer until removed,
puts its grade out of date when it changes, and each grade keeps the note it was made with."""

from collections.abc import Callable
from typing import Any, override

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session, sessionmaker

from tests.integration.test_grading import progress, start, status_of
from tests.integration.test_pseudonymization import Ready
from trace_app.jobs.grade_answers import GradeAnswers
from trace_app.jobs.handler import JobContext
from trace_app.jobs.regrade_answer import RegradeAnswer
from trace_app.jobs.regrade_exercise import RegradeExercise
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderUnavailableError,
    TextBlock,
)
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.services.jobs import GRADE_JOB, REGRADE_EXERCISE_JOB, REGRADE_JOB
from trace_app.storage.data_dir import DataDir

type Json = Any


class Recorder:
    """Grades like the fake grader (always a valid result) and keeps every grading request."""

    name: str = "fake"

    def __init__(self) -> None:
        self.requests: list[GradeRequest] = []
        self.fake = FakeBackend(lambda: FakeSettings(invalid_percent=0, flag_percent=0))

    def grade(self, request: GradeRequest) -> GradeReply:
        self.requests.append(request)
        return self.fake.grade(request)

    def ask(self, request: AiRequest) -> GradeReply:
        return self.fake.ask(request)


def text(request: GradeRequest) -> str:
    return "".join(b.text for b in request.answer if isinstance(b, TextBlock))


@pytest.fixture
def work(sessions: sessionmaker[Session], data_dir: DataDir) -> Callable[[GraderBackend], None]:
    """Runs every waiting grading run and re-grade to its end, in this thread."""

    def run(grader: GraderBackend) -> None:
        worker = JobWorker(
            context=JobContext(session_factory=sessions, data_dir=data_dir, grader=grader),
            handlers={
                GRADE_JOB: GradeAnswers(),
                REGRADE_JOB: RegradeAnswer(),
                REGRADE_EXERCISE_JOB: RegradeExercise(),
            },
        )
        while worker.run_next():
            pass

    return run


@pytest.fixture
def graded(exam: Ready, client: TestClient, work: Callable[[GraderBackend], None]) -> list[Json]:
    """The exam graded and in the review; its written answers (first exercise first)."""
    assert start(client, exam.id).status_code == 201
    work(Recorder())
    assert status_of(client, exam.id) == "review"
    answers: list[Json] = []
    for exercise in exam.exercises:
        found: Json = client.get(url=f"/api/exercises/{exercise}/results").json()
        answers += [a for a in found["answers"] if a["state"] == "graded"]
    return answers


def save(client: TestClient, sheet_id: int, note: str | None) -> Response:
    return client.put(url=f"/api/answer-sheets/{sheet_id}/note", json={"note": note})


def detail(client: TestClient, sheet_id: int) -> Json:
    return client.get(url=f"/api/answer-sheets/{sheet_id}/result").json()


def test_a_note_grades_the_answer_again_with_it_and_stays(
    exam: Ready,
    client: TestClient,
    graded: list[Json],
    work: Callable[[GraderBackend], None],
) -> None:
    sheet: int = int(graded[0]["sheet_id"])
    saved: Json = save(client, sheet, "  The student wrote x = 5, not x = 3.  ").json()
    assert saved["note"] == "The student wrote x = 5, not x = 3."
    assert saved["answer"]["state"] == "stale"  # the note changed what the AI would get
    assert saved["grade"]["teacher_context"] is None

    queued: Json = client.post(url=f"/api/answer-sheets/{sheet}/regrade").json()
    assert queued["regrading"]["status"] == "queued"
    again = client.post(url=f"/api/answer-sheets/{sheet}/regrade")
    assert again.json()["code"] == "regrade_running"
    grader = Recorder()
    work(grader)
    [request] = grader.requests
    assert request.pseudonym == graded[0]["pseudonym"]
    assert "Note from the teacher about this answer:\n\nThe student wrote x = 5" in text(request)

    found: Json = detail(client, sheet)
    assert found["answer"]["state"] == "graded"
    assert found["regrading"] is None
    assert found["grade"]["teacher_context"] == "The student wrote x = 5, not x = 3."
    assert status_of(client, exam.id) == "review"  # a re-run doesn't move the exam

    # Graded again without a change: the note goes along again.
    assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    grader = Recorder()
    work(grader)
    assert "The student wrote x = 5" in text(grader.requests[0])
    # Removing it puts the grade out of date; the next grading goes without it.
    assert save(client, sheet, "").json()["answer"]["state"] == "stale"
    assert detail(client, sheet)["note"] is None
    assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    grader = Recorder()
    work(grader)
    assert "Note from the teacher" not in text(grader.requests[0])
    assert detail(client, sheet)["grade"]["teacher_context"] is None


def test_any_graded_answer_can_be_graded_again_without_a_note(
    client: TestClient, graded: list[Json], work: Callable[[GraderBackend], None]
) -> None:
    sheet: int = int(graded[1]["sheet_id"])
    before: Json = detail(client, sheet)
    assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    grader = Recorder()
    work(grader)
    assert len(grader.requests) == 1
    after: Json = detail(client, sheet)
    assert after["grade"]["created_at"] > before["grade"]["created_at"]
    assert len(after["calls"]) == len(before["calls"]) + 1  # the old grade's call stays


def test_a_note_naming_a_student_is_refused(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    student: Json = client.get(url=f"/api/exams/{exam.id}/matching").json()["students"][0]
    sheet: int = int(graded[0]["sheet_id"])
    refused = save(client, sheet, f"{student['last_name'].upper()} wrote 5")
    assert refused.json()["code"] == "note_names_student"
    assert detail(client, sheet)["note"] is None


def test_blank_answers_and_exams_not_yet_graded_are_refused(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    blank: Json = next(
        a
        for e in exam.exercises
        for a in client.get(url=f"/api/exercises/{e}/results").json()["answers"]
        if a["state"] == "blank"
    )
    assert save(client, blank["sheet_id"], "Look again").json()["code"] == "answer_blank"
    regrade = client.post(url=f"/api/answer-sheets/{blank['sheet_id']}/regrade")
    assert regrade.json()["code"] == "answer_blank"
    # Back to the scans: notes and re-runs wait until it's confirmed again.
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    refused = save(client, graded[0]["sheet_id"], "x = 5")
    assert refused.json()["code"] == "not_pseudonymized"


def test_going_back_to_the_scans_cancels_a_waiting_re_run(
    exam: Ready, client: TestClient, graded: list[Json], work: Callable[[GraderBackend], None]
) -> None:
    sheet: int = int(graded[0]["sheet_id"])
    assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    grader = Recorder()
    work(grader)
    assert grader.requests == []
    assert progress(client, exam.id)["graded"] == len(graded)


class Broken(Recorder):
    """Can't work at all (e.g. logged out)."""

    @override
    def grade(self, request: GradeRequest) -> GradeReply:
        raise GraderUnavailableError("Claude Code isn't logged in")


def test_a_re_run_that_failed_says_so_until_the_next_one(
    client: TestClient, graded: list[Json], work: Callable[[GraderBackend], None]
) -> None:
    sheet: int = int(graded[0]["sheet_id"])
    assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    work(Broken())
    found: Json = detail(client, sheet)
    assert found["regrading"]["status"] == "failed"
    assert "logged in" in found["regrading"]["error"]
    assert found["grade"] is not None  # the grade it had stays
    assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    work(Recorder())
    assert detail(client, sheet)["regrading"] is None
