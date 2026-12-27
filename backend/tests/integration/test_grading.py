"""Grading (M7 steps 2, 4 and 5): a run gives every answer a result, one AI call each, checked
against the rubric and tried once more; blank answers cost no call; the usage limit pauses the
run; nothing goes out before the pseudonymization is confirmed; stale grades are graded again;
grades and calls are never changed, and a graded copy changes only after the teacher agrees
to lose its grades. The results show per exercise, per answer and in full; the sidebar lists
the recent runs."""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import ScanSets
from tests.helpers import (
    answer,
    name_box,
    rubric_for,
    save_regions,
    scans_of,
    sheets,
    strip_of,
    write_lock_free,
)
from tests.integration.test_pseudonymization import Ready
from trace_app.db.base import utc_now
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.grading import AIGrade, LLMCall
from trace_app.db.models.job import Job
from trace_app.jobs.grade_answers import GradeAnswers
from trace_app.jobs.handler import JobContext
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderError,
    GraderUnavailableError,
    UsageLimitError,
)
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.services import grading
from trace_app.services.errors import ConflictError
from trace_app.storage.data_dir import DataDir

type Json = Any
type Answer = Literal["ok", "broken", "error", "unavailable", "limit"]


class Scripted:
    """A grader that answers as `script` says for each request: a valid result, one that
    fails the checks, a failed call, an unavailable grader, or the usage limit."""

    name: str = "fake"

    def __init__(self, script: Callable[[GradeRequest], Answer]) -> None:
        self.script: Callable[[GradeRequest], Answer] = script
        self.requests: list[GradeRequest] = []

    def ask(self, request: AiRequest) -> GradeReply:
        raise GraderError("not for grading")

    def grade(self, request: GradeRequest) -> GradeReply:
        self.requests.append(request)
        match self.script(request):
            case "ok":
                return FakeBackend(lambda: FakeSettings(invalid_percent=0)).grade(request)
            case "broken":
                return FakeBackend(lambda: FakeSettings(invalid_percent=100)).grade(request)
            case "error":
                raise GraderError("The call timed out", raw='{"type": "system"}')
            case "unavailable":
                raise GraderUnavailableError("Claude Code isn't logged in")
            case "limit":
                raise UsageLimitError(resume_after=utc_now() + timedelta(hours=1))


def always(what: Answer) -> Scripted:
    return Scripted(lambda _request: what)


def first_then(first: Answer, then: Answer) -> Scripted:
    return Scripted(lambda request: first if request.attempt == 1 else then)


@pytest.fixture
def exam(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> Ready:
    """Confirmed: 3 copies, 2 exercises each; the first answer blank by the teacher's choice, the
    others not, so 5 answers go to the AI."""
    ready = Ready(client, scan_sets, run_jobs)
    ready.make_ready()
    for number, sheet in enumerate(s for copy in ready.copies for s in sheets(client, copy)):
        url: str = f"/api/answer-sheets/{sheet['id']}/blank"
        assert client.put(url=url, json={"blank": number == 0}).status_code == 200
    assert ready.confirm().status_code == 200
    return ready


@pytest.fixture
def grade_with(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> Callable[[GraderBackend], None]:
    """Runs every waiting grading run to its end (or pause), in this thread."""

    def run(grader: GraderBackend) -> None:
        worker = JobWorker(
            context=JobContext(session_factory=sessions, data_dir=data_dir, grader=grader),
            handlers={grading.GRADE_JOB: GradeAnswers()},
        )
        while worker.run_next():
            pass

    return run


def start(client: TestClient, exam_id: int) -> Response:
    return client.post(url=f"/api/exams/{exam_id}/grading/run", json={})


def progress(client: TestClient, exam_id: int) -> Json:
    response: Response = client.get(url=f"/api/exams/{exam_id}/grading")
    assert response.status_code == 200, response.json()
    return response.json()


def status_of(client: TestClient, exam_id: int) -> Json:
    return client.get(url=f"/api/exams/{exam_id}").json()["status"]


def grades(session: Session) -> list[AIGrade]:
    """Closes the session afterwards: an open one keeps the database locked for the API."""
    found: list[AIGrade] = list(session.scalars(select(AIGrade).order_by(AIGrade.id)))
    session.close()
    return found


def calls(session: Session) -> list[LLMCall]:
    found: list[LLMCall] = list(session.scalars(select(LLMCall).order_by(LLMCall.id)))
    session.close()
    return found


def test_a_run_grades_every_answer_and_the_exam_moves_on_to_review(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    started: Response = start(client, exam.id)
    assert started.status_code == 201, started.json()
    assert started.json()["run"]["status"] == "queued"
    assert (started.json()["answers"], started.json()["open"]) == (6, 6)

    grader: Scripted = always("ok")
    grade_with(grader)

    found: Json = progress(client, exam.id)
    assert {k: found[k] for k in ("answers", "graded", "blank", "by_hand", "stale", "open")} == {
        "answers": 6,
        "graded": 5,
        "blank": 1,
        "by_hand": 0,
        "stale": 0,
        "open": 0,
    }
    assert (found["run"]["status"], found["run"]["done"], found["run"]["total"]) == ("done", 6, 6)
    assert status_of(client, exam.id) == "review"

    pseudonyms: dict[int, str] = {s.id: s.pseudonym for s in session.scalars(select(AnswerSheet))}
    session.close()
    made: list[LLMCall] = calls(session)
    assert len(made) == len(grader.requests) == 5
    for grade in grades(session):
        if grade.outcome == "graded":
            call: LLMCall = next(c for c in made if c.id == grade.llm_call_id)
            assert call.pseudonyms == [pseudonyms[grade.answer_sheet_id]]
            assert (call.status, call.purpose, call.backend, call.attempt) == (
                "ok",
                "grade",
                "fake",
                1,
            )
            assert [item["criterion_id"] for item in grade.breakdown] == ["setup", "result"]
            assert float(grade.points or 0) == sum(
                float(str(item["points"])) for item in grade.breakdown
            )

    # Only pseudonyms went out: no student's name, and no picture, only its checksum.
    stored: str = json.dumps([call.request for call in made])
    students: Json = client.get(url=f"/api/exams/{exam.id}/matching").json()["students"]
    assert not [s for s in students if s["last_name"] in stored or s["first_name"] in stored]
    assert '"sha256"' in stored
    assert '"data"' not in stored


def test_a_blank_answer_gets_zero_points_and_a_flag_without_a_call(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    blank_sheet: Json = sheets(client, exam.copies[0])[0]["id"]
    assert start(client, exam.id).status_code == 201
    grader: Scripted = always("ok")
    grade_with(grader)

    (grade,) = [g for g in grades(session) if g.answer_sheet_id == blank_sheet]
    assert (grade.outcome, grade.points, grade.llm_call_id) == ("blank", 0, None)
    assert [flag["type"] for flag in grade.flags] == ["blank"]
    assert [(item["criterion_id"], item["points"]) for item in grade.breakdown] == [
        ("setup", 0.0),
        ("result", 0.0),
    ]
    sent: set[str] = {request.pseudonym for request in grader.requests}
    assert session.get_one(entity=AnswerSheet, ident=blank_sheet).pseudonym not in sent


def test_a_result_that_fails_the_checks_is_tried_once_more_with_its_problems(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    assert start(client, exam.id).status_code == 201
    grader: Scripted = first_then("broken", "ok")
    grade_with(grader)

    assert progress(client, exam.id)["graded"] == 5
    made: list[LLMCall] = calls(session)
    assert sorted((c.attempt, c.status) for c in made) == [(1, "invalid")] * 5 + [(2, "ok")] * 5
    invalid: list[LLMCall] = [c for c in made if c.status == "invalid"]
    assert all("but the breakdown adds up to" in (c.error or "") for c in invalid)
    retries: list[GradeRequest] = [r for r in grader.requests if r.attempt == 2]
    assert all("was rejected" in json.dumps(r.record()) for r in retries)
    assert {g.llm_call_id for g in grades(session) if g.outcome == "graded"} == {
        c.id for c in made if c.status == "ok"
    }


@pytest.mark.parametrize(argnames="failure", argvalues=["broken", "error"])
def test_twice_no_usable_result_leaves_the_answer_to_the_teacher(
    failure: Answer,
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always(failure))

    found: Json = progress(client, exam.id)
    assert (found["graded"], found["by_hand"], found["blank"], found["open"]) == (0, 5, 1, 0)
    assert status_of(client, exam.id) == "review"  # every answer has a result
    made: list[LLMCall] = calls(session)
    assert len(made) == 10
    expected: str = "invalid" if failure == "broken" else "error"
    assert {c.status for c in made} == {expected}
    for grade in (g for g in grades(session) if g.outcome == "failed"):
        assert grade.points is None
        (flag,) = grade.flags
        assert flag["type"] == "invalid_output"
        assert flag["reason"] not in (None, "")  # what went wrong, for the teacher
        last: LLMCall = next(c for c in made if c.id == grade.llm_call_id)
        assert last.attempt == 2
    if failure == "error":
        # What the backend printed before it failed is kept with the call.
        assert all(c.response_raw == '{"type": "system"}' and c.model is None for c in made)
        assert {c.error for c in made} == {"The call timed out"}


def test_a_failed_call_is_tried_once_more(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(first_then("error", "ok"))
    assert progress(client, exam.id)["graded"] == 5
    assert (
        sorted((c.attempt, c.status) for c in calls(session))
        == [(1, "error")] * 5 + [(2, "ok")] * 5
    )


def test_the_usage_limit_pauses_the_run_and_it_goes_on_after_resuming(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always("limit"))

    paused: Json = progress(client, exam.id)
    assert (paused["run"]["status"], paused["run"]["pause_reason"]) == ("paused", "usage_limit")
    assert paused["run"]["resume_after"] is not None
    # Only the blank answer has its result: it needs no call.
    assert (paused["open"], paused["blank"], calls(session)) == (5, 1, [])
    assert status_of(client, exam.id) == "grading"

    resumed: Response = client.post(url=f"/api/jobs/{paused['run']['id']}/resume")
    assert resumed.status_code == 200, resumed.json()
    grade_with(always("ok"))
    assert progress(client, exam.id)["open"] == 0
    assert status_of(client, exam.id) == "review"


def test_a_grader_that_cannot_work_stops_the_run_with_its_message(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always("unavailable"))

    found: Json = progress(client, exam.id)
    assert found["run"]["status"] == "failed"
    assert "logged in" in found["run"]["error"]
    assert calls(session) == []
    assert status_of(client, exam.id) == "grading"


def test_nothing_goes_to_the_ai_before_the_pseudonymization_is_confirmed(
    client: TestClient,
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
    sessions: sessionmaker[Session],
    data_dir: DataDir,
) -> None:
    ready = Ready(client, scan_sets, run_jobs)
    ready.make_ready()  # ready, but not confirmed
    refused: Response = start(client, ready.id)
    assert (refused.status_code, refused.json()["code"]) == (409, "not_pseudonymized")

    grader: Scripted = always("ok")
    sheet: Json = sheets(client, ready.copies[1])[0]["id"]
    with pytest.raises(expected_exception=ConflictError) as raised:
        grading.grade_answer(sessions, data_dir, grader, sheet)
    assert raised.value.code == "not_pseudonymized"
    assert grader.requests == []


def test_one_run_at_a_time_and_only_while_the_exam_is_being_graded(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
) -> None:
    assert start(client, exam.id).status_code == 201
    second: Response = start(client, exam.id)
    assert (second.status_code, second.json()["code"]) == (409, "grading_running")
    grade_with(always("ok"))
    after: Response = start(client, exam.id)  # in review now
    assert (after.status_code, after.json()["code"]) == (409, "exam_not_grading")

    with pytest.raises(expected_exception=ConflictError) as raised:
        grading.start(session, exam.id, grader_ready=False)
    assert raised.value.code in {"exam_not_grading", "grader_unavailable"}


def test_a_run_can_wait_for_its_start_time(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None]
) -> None:
    now = utc_now()
    night: dict[str, str] = {
        "start_at": (now + timedelta(hours=2)).isoformat(),
        "end_at": (now + timedelta(hours=6)).isoformat(),
    }
    started: Response = client.post(url=f"/api/exams/{exam.id}/grading/run", json=night)
    assert started.status_code == 201, started.json()
    assert started.json()["run"]["status"] == "scheduled"
    grader: Scripted = always("ok")
    grade_with(grader)  # not its time yet
    assert (progress(client, exam.id)["open"], grader.requests) == (6, [])


def test_going_back_to_the_scans_cancels_a_run_on_its_way(exam: Ready, client: TestClient) -> None:
    run: Json = start(client, exam.id).json()["run"]["id"]
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    assert client.get(url=f"/api/jobs/{run}").json()["status"] == "cancelled"


def test_a_moved_region_or_a_new_rubric_makes_grades_stale_and_the_next_run_grades_them(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    first, second = exam.exercises
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200

    # Exercise 1's region moves: its 3 answers are stale (one of them blank: no call).
    save_regions(
        client, exam.form, [answer(first, page=1, y=0.32), answer(second, page=2), name_box()]
    )
    assert exam.confirm().status_code == 200
    found: Json = progress(client, exam.id)
    assert (found["stale"], found["open"]) == (3, 0)
    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    assert (progress(client, exam.id)["stale"], len(calls(session))) == (0, 5 + 2)

    # Exercise 2 gets a new rubric version: its 3 answers are stale.
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    url: str = f"/api/exercises/{second}/rubric-draft"
    draft: Json = rubric_for(points=4) | {"notes": "Be generous with the setup."}
    assert client.put(url=url, json=draft).status_code == 200
    assert client.post(url=f"{url}/confirm").status_code == 200
    assert exam.confirm().status_code == 200
    assert progress(client, exam.id)["stale"] == 3
    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    assert (progress(client, exam.id)["stale"], len(calls(session))) == (0, 7 + 3)
    assert status_of(client, exam.id) == "review"


class OneAtATime(GradeAnswers):
    concurrency: int = 1


def test_cutting_an_answer_for_the_ai_lets_others_write_meanwhile(
    exam: Ready,
    client: TestClient,
    sessions: sessionmaker[Session],
    data_dir: DataDir,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every answer's pictures are cut before its call: meanwhile no transaction may hold the
    database, or the teacher's requests wait behind the run. One answer at a time, so another
    answer's short transaction can't be holding it by chance."""
    lock_free: list[bool] = []
    cut_part: Callable[..., Image.Image | None] = grading.cut_part

    def checked(*args: Any, **kwargs: Any) -> Image.Image | None:  # noqa: ANN401 -- passed on
        lock_free.append(write_lock_free(data_dir.database))
        return cut_part(*args, **kwargs)

    monkeypatch.setattr(grading, "cut_part", checked)
    assert start(client, exam.id).status_code == 201
    worker = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=data_dir, grader=always("ok")),
        handlers={grading.GRADE_JOB: OneAtATime()},
    )
    while worker.run_next():
        pass
    assert len(lock_free) >= 5  # the 5 answers that go to the AI
    assert all(lock_free)


def test_grades_and_calls_are_never_changed(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    with pytest.raises(expected_exception=IntegrityError, match="never changed"):
        session.execute(update(AIGrade).values(feedback="Better"))
    session.rollback()
    with pytest.raises(expected_exception=IntegrityError, match="never changed"):
        session.execute(update(LLMCall).values(response_raw="{}"))


# ---- Graded copies after going back to the scans ----


@pytest.fixture
def graded(exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None]) -> Ready:
    """Graded, then back to the scans (a late scan)."""
    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    return exam


def graded_copies(session: Session) -> set[int]:
    found: set[int] = set(
        session.scalars(
            select(AnswerSheet.submission_id).join(
                AIGrade, AIGrade.answer_sheet_id == AnswerSheet.id
            )
        )
    )
    session.close()
    return found


def test_the_scans_and_students_steps_mark_graded_copies(graded: Ready, client: TestClient) -> None:
    scans: Json = scans_of(client, graded.id)
    assert [copy["graded"] for copy in scans["copies"]] == [True, True, True]
    matching: Json = client.get(url=f"/api/exams/{graded.id}/matching").json()
    assert [copy["graded"] for copy in matching["copies"]] == [True, True, True]
    set_aside: Response = client.post(
        url=f"/api/copies/{graded.copies[0]}/set-aside", params={"delete_grades": True}
    )
    assert set_aside.status_code == 200
    assert [c["graded"] for c in scans_of(client, graded.id)["copies"]] == [True, True]


def test_setting_a_graded_copy_aside_asks_first_then_deletes_only_its_grades(
    graded: Ready, client: TestClient, session: Session
) -> None:
    copy: int = graded.copies[1]
    refused: Response = client.post(url=f"/api/copies/{copy}/set-aside")
    assert (refused.status_code, refused.json()["code"]) == (409, "copies_graded")
    assert refused.json()["ids"] == [copy]
    assert graded_copies(session) == set(graded.copies)

    done: Response = client.post(
        url=f"/api/copies/{copy}/set-aside", params={"delete_grades": True}
    )
    assert done.status_code == 200, done.json()
    assert graded_copies(session) == set(graded.copies) - {copy}
    assert len(calls(session)) == 5  # the calls stay
    event: AuditEvent = session.scalars(
        select(AuditEvent).where(AuditEvent.action == "grades_deleted")
    ).one()
    assert event.payload == {"copies": [copy], "grades": 2}


def test_in_the_page_strip_turning_makes_grades_stale_but_moving_pages_asks(
    graded: Ready, client: TestClient, session: Session
) -> None:
    turned: Json = strip_of(scans_of(client, graded.id))
    scans: Json = scans_of(client, graded.id)
    third_copy: Json = scans["copies"][2]
    for page in turned["pages"]:
        if page["id"] == third_copy["page_ids"][0]:
            page["rotation"] = 180
    assert client.put(url=f"/api/exams/{graded.id}/strip", json=turned).status_code == 200
    assert graded_copies(session) == set(graded.copies)  # kept, only stale
    assert exam_stale(client, graded) == 1  # its first exercise, on the turned page

    second_copy: Json = scans["copies"][1]
    aside: Json = strip_of(scans_of(client, graded.id))
    for page in aside["pages"]:
        if page["id"] == second_copy["page_ids"][-1]:
            page["copy_index"] = None  # its last page set aside
    refused: Response = client.put(url=f"/api/exams/{graded.id}/strip", json=aside)
    assert (refused.status_code, refused.json()["code"]) == (409, "copies_graded")
    assert refused.json()["ids"] == [second_copy["id"]]
    done: Response = client.put(
        url=f"/api/exams/{graded.id}/strip", json=aside | {"delete_grades": True}
    )
    assert done.status_code == 200, done.json()
    assert graded_copies(session) == set(graded.copies) - {second_copy["id"]}


def exam_stale(client: TestClient, ready: Ready) -> Json:
    """Stale grades, seen once the exam is confirmed again."""
    assert ready.confirm().status_code == 200
    stale: Json = progress(client, ready.id)["stale"]
    assert client.post(url=f"/api/exams/{ready.id}/back-to-scans").status_code == 200
    return stale


def test_deleting_the_upload_of_a_graded_copy_asks_first(
    graded: Ready, client: TestClient, session: Session
) -> None:
    scans: Json = scans_of(client, graded.id)
    copy: Json = scans["copies"][0]
    upload: int = next(p["upload_id"] for p in scans["pages"] if p["id"] == copy["page_ids"][0])
    refused: Response = client.post(url="/api/uploads/delete", json={"ids": [upload]})
    assert (refused.status_code, refused.json()["code"]) == (409, "copies_graded")
    done: Response = client.post(
        url="/api/uploads/delete", json={"ids": [upload], "delete_grades": True}
    )
    assert done.status_code == 204
    assert graded_copies(session) == set(graded.copies) - {copy["id"]}
    assert len(calls(session)) == 5


# ---- Results (M7 step 4) ---------------------------------------------------------------------


def results(client: TestClient, exam_id: int) -> Json:
    response: Response = client.get(url=f"/api/exams/{exam_id}/grading/results")
    assert response.status_code == 200, response.json()
    return response.json()


def test_the_results_count_each_exercises_answers_and_average_their_points(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    before: Json = results(client, exam.id)
    assert [(r["exercise_id"], r["answers"], r["open"], r["mean_points"]) for r in before] == [
        (exam.exercises[0], 3, 3, None),
        (exam.exercises[1], 3, 3, None),
    ]

    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    found: list[AIGrade] = grades(session)
    points: dict[int, list[float]] = {}
    with Session(bind=session.get_bind()) as reading:
        for grade in found:
            sheet: AnswerSheet = reading.get_one(entity=AnswerSheet, ident=grade.answer_sheet_id)
            points.setdefault(sheet.exercise_id, []).append(float(grade.points or 0))
    first, second = results(client, exam.id)
    assert (first["graded"], first["blank"], first["open"], first["max_points"]) == (2, 1, 0, 4)
    flagged: int = sum(g.outcome == "graded" and bool(g.flags) for g in found)
    assert first["flagged"] + second["flagged"] == flagged
    assert first["mean_points"] == round(sum(points[exam.exercises[0]]) / 3, 2)
    assert (second["graded"], second["blank"]) == (3, 0)
    assert second["mean_points"] == round(sum(points[exam.exercises[1]]) / 3, 2)


def test_answers_the_ai_could_not_grade_are_left_out_of_the_average(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None]
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always("broken"))
    first, second = results(client, exam.id)
    assert (first["by_hand"], first["blank"], first["mean_points"]) == (2, 1, 0)
    assert (second["by_hand"], second["mean_points"]) == (3, None)


def test_an_exercises_answers_come_by_copy_with_points_flags_and_pictures(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None]
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(always("ok"))
    found: Json = client.get(url=f"/api/exercises/{exam.exercises[0]}/results").json()
    answers: Json = found["answers"]
    assert (found["exercise_id"], found["max_points"]) == (exam.exercises[0], 4)
    assert [a["copy_number"] for a in answers] == [1, 2, 3]
    assert [a["state"] for a in answers] == ["blank", "graded", "graded"]
    assert (answers[0]["points"], answers[0]["flags"][0]["type"]) == (0, "blank")
    assert all(a["parts"][0]["picture_url"] for a in answers)
    matching: Json = client.get(url=f"/api/exams/{exam.id}/matching").json()
    owners: dict[int, int] = {c["id"]: c["student_id"] for c in matching["copies"]}
    assert all(a["student"]["id"] == owners[a["copy_id"]] for a in answers)

    missing: Response = client.get(url="/api/exercises/999/results")
    assert (missing.status_code, missing.json()["code"]) == (404, "exercise_not_found")


def test_an_answer_in_full_shows_its_criteria_and_every_ai_call(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None]
) -> None:
    sheet_id: Json = sheets(client, exam.copies[1])[0]["id"]
    url: str = f"/api/answer-sheets/{sheet_id}/result"
    before: Json = client.get(url=url).json()
    assert (before["answer"]["state"], before["grade"], before["calls"]) == ("open", None, [])

    assert start(client, exam.id).status_code == 201
    grade_with(first_then("broken", "ok"))
    found: Json = client.get(url=url).json()
    grade: Json = found["grade"]
    assert (found["answer"]["state"], grade["outcome"], grade["rubric_version"]) == (
        "graded",
        "graded",
        1,
    )
    assert [(c["criterion_id"], c["description"], c["max_points"]) for c in grade["breakdown"]] == [
        ("setup", "Set up correctly", 3),
        ("result", "Correct result", 1),
    ]
    assert grade["points"] == sum(c["points"] for c in grade["breakdown"])
    assert grade["transcription"]
    assert grade["feedback"]
    retried, first = found["calls"]  # newest first
    assert (retried["attempt"], retried["status"], retried["of_grade"]) == (2, "ok", True)
    assert (first["attempt"], first["status"], first["of_grade"]) == (1, "invalid", False)
    assert first["error"]
    assert isinstance(retried["input_tokens"], int)
    assert retried["response_raw"]

    # A new rubric version: the old grade is shown, marked stale.
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    draft_url: str = f"/api/exercises/{exam.exercises[0]}/rubric-draft"
    draft: Json = rubric_for(points=4) | {"notes": "Be generous."}
    assert client.put(url=draft_url, json=draft).status_code == 200
    assert client.post(url=f"{draft_url}/confirm").status_code == 200
    stale: Json = client.get(url=url).json()
    assert (stale["answer"]["state"], stale["grade"]["rubric_version"]) == ("stale", 1)

    missing: Response = client.get(url="/api/answer-sheets/999/result")
    assert missing.status_code == 404


# ---- Recent runs for the sidebar (M7 step 5) -------------------------------------------------


def recent(client: TestClient) -> list[tuple[int, str]]:
    response: Response = client.get(url="/api/grading/runs")
    assert response.status_code == 200, response.json()
    return [(run["job"]["id"], run["job"]["status"]) for run in response.json()]


def ended(sessions: sessionmaker[Session], run: Json, status: str, days_ago: int) -> None:
    with sessions.begin() as session:
        session.execute(
            update(Job)
            .where(Job.id == run)
            .values(status=status, finished_at=utc_now() - timedelta(days=days_ago))
        )


def test_the_sidebar_lists_grading_runs_until_a_week_after_they_ended(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    sessions: sessionmaker[Session],
) -> None:
    assert recent(client) == []  # preparing the scans and reading names aren't grading runs
    run: Json = start(client, exam.id).json()["run"]["id"]
    shown: Json = client.get(url=f"/api/exams/{exam.id}").json()
    assert client.get(url="/api/grading/runs").json()[0]["exam"] == {
        "id": exam.id,
        "code": shown["exam_code"],
        "title": shown["title"],
    }
    assert recent(client) == [(run, "queued")]

    grade_with(always("ok"))
    assert recent(client) == [(run, "done")]
    ended(sessions, run, "failed", days_ago=6)
    assert recent(client) == [(run, "failed")]
    ended(sessions, run, "done", days_ago=8)
    assert recent(client) == []


def test_a_cancelled_run_is_not_listed(exam: Ready, client: TestClient) -> None:
    run: Json = start(client, exam.id).json()["run"]["id"]
    assert client.post(url=f"/api/jobs/{run}/cancel").status_code == 200
    assert recent(client) == []
