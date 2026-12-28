"""Pass 2 of the AI import of exercises (rubric drafts, solutions, checks) and the AI's notes,
through the API, with a scripted AI."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from tests.helpers import create_class, create_course, create_exam, create_exercise, create_module
from tests.integration.test_exam_import_api import Scripted, found, pdf, upload
from tests.integration.test_exam_import_api import exercise as item
from trace_app.db.models.grading import LLMCall
from trace_app.jobs.exam_import import ImportExercises
from trace_app.jobs.handler import JobContext
from trace_app.jobs.import_drafts import DraftExercises, RequestedDrafts
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import (
    GraderBackend,
    GraderError,
    GraderUnavailableError,
    ImageBlock,
    TextBlock,
)
from trace_app.llm.fake import FakeBackend
from trace_app.services import exam_import, import_drafts
from trace_app.storage.data_dir import DataDir

type Json = dict[str, Any]


def rubric(*points: float) -> Json:
    """A rubric as the AI returns it, one criterion per number."""
    return {
        "criteria": [
            {"id": f"c{n}", "description": f"Part {n}", "max_points": p, "levels": []}
            for n, p in enumerate(points, start=1)
        ],
        "accepted_alternatives": [],
        "common_mistakes": [],
        "notes": "",
    }


def drafted(**fields: Any) -> Json:  # noqa: ANN401 -- JSON
    return {
        "sample_solution": "",
        "solution_findings": "",
        "corrected_solution": "",
        "rubric": rubric(2, 2),
        "rubric_findings": "",
        "corrected_rubric": rubric(),
        "task_findings": "",
    } | fields


@pytest.fixture
def form_id(client: TestClient) -> int:
    course_id: int = create_course(
        client, class_id=create_class(client), module_id=create_module(client), term="2026/27"
    )
    exam_id: int = create_exam(client, course_id)
    return int(client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["id"])


@pytest.fixture
def run(sessions: sessionmaker[Session], data_dir: DataDir) -> Callable[[GraderBackend], None]:
    """Runs every waiting job of both passes to its end, in this thread."""

    def run_all(preparer: GraderBackend) -> None:
        worker = JobWorker(
            context=JobContext(session_factory=sessions, data_dir=data_dir, preparer=preparer),
            handlers={
                exam_import.IMPORT_JOB: ImportExercises(),
                import_drafts.IMPORT_DRAFT_JOB: DraftExercises(),
                import_drafts.REQUESTED_DRAFT_JOB: RequestedDrafts(),
            },
        )
        while worker.run_next():
            pass

    return run_all


def the_import(client: TestClient, form_id: int) -> Json:
    [record] = client.get(url=f"/api/forms/{form_id}/imports").json()
    return record


def detail(client: TestClient, form_id: int) -> Json:
    """The import's one exercise, with everything."""
    [exercise_id] = the_import(client, form_id)["exercise_ids"]
    return client.get(url=f"/api/exercises/{exercise_id}").json()


def draft_of(exercise: Json) -> Json:
    version: Json = exercise["rubric_versions"][-1]
    assert version["confirmed_at"] is None
    return version


def test_the_fake_drafts_every_imported_exercise(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None], session: Session
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201

    run(FakeBackend())

    record: Json = the_import(client, form_id)
    assert record["draft_job"]["status"] == "done"
    assert record["draft_job"]["total"] == 3
    for exercise_id in record["exercise_ids"]:
        exercise: Json = client.get(url=f"/api/exercises/{exercise_id}").json()
        assert (exercise["ai_draft"], exercise["sample_solution"]) == ("done", "")
        [note] = exercise["open_notes"]  # the AI's solution waits as a suggestion
        assert (note["about"], note["suggested_solution"]) == ("solution", "(Fake sample solution)")
        assert note["text"].startswith("Es war keine Musterlösung gegeben")
        version: Json = draft_of(exercise)
        assert version["origin"] == "imported"
        assert [c["max_points"] for c in version["rubric"]["criteria"]] == [exercise["max_points"]]
        assert exercise["rubric_problems"] == []
    calls = session.scalars(
        statement=select(LLMCall).where(LLMCall.purpose == "exam_import_draft")
    ).all()
    assert len(calls) == 3
    assert {call.prompt_version for call in calls} == {"exam_import_draft_v2"}


def test_given_solution_and_marking_scheme_are_kept_and_checked(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    ai = Scripted(
        found(
            item(
                "1",
                sample_solution="int alter = 17;",
                rubric_text="Variable: 2 Punkte. Ausgabe: 1 Punkt.",
            )
        ),
        drafted(
            rubric=rubric(2, 1),  # as given: 3 of 4 points
            rubric_findings="Die Punkte ergeben 3 statt 4.",
            corrected_rubric=rubric(2, 2),
            solution_findings="Die Ausgabe fehlt.",
            corrected_solution="int alter = 17;\nSystem.out.println(alter);",
            sample_solution="ignored: one was given",
            task_findings="Unklar, ob die Zahl fest sein darf.",
        ),
    )

    run(ai)

    request = ai.requests[1]
    assert request.purpose == "exam_import_draft"
    texts: str = "\n".join(block.text for block in request.blocks if isinstance(block, TextBlock))
    assert "Variable: 2 Punkte. Ausgabe: 1 Punkt." in texts
    assert "int alter = 17;" in texts
    assert "# Exam page 1" in texts
    assert any(isinstance(block, ImageBlock) for block in request.blocks)
    exercise: Json = detail(client, form_id)
    assert (exercise["sample_solution"], exercise["solution_by_ai"]) == ("int alter = 17;", False)
    assert [c["max_points"] for c in draft_of(exercise)["rubric"]["criteria"]] == [2, 1]
    assert [p["code"] for p in exercise["rubric_problems"]] == ["points_dont_add_up"]
    notes: list[Json] = exercise["open_notes"]
    assert [(n["about"], n["text"]) for n in notes] == [
        ("task", "Unklar, ob die Zahl fest sein darf."),
        ("solution", "Die Ausgabe fehlt."),
        ("rubric", "Die Punkte ergeben 3 statt 4."),
    ]
    assert notes[0]["suggested_solution"] is None
    assert notes[0]["suggested_rubric"] is None
    assert notes[1]["suggested_solution"] == "int alter = 17;\nSystem.out.println(alter);"
    assert [c["max_points"] for c in notes[2]["suggested_rubric"]["criteria"]] == [2, 2]
    assert exercise["open_note_count"] == 3


def test_notes_are_applied_dismissed_and_undone(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run(
        Scripted(
            found(item("1", sample_solution="old", rubric_text="2 + 1")),
            drafted(
                rubric=rubric(2, 1),
                rubric_findings="3 statt 4",
                corrected_rubric=rubric(2, 2),
                solution_findings="falsch",
                corrected_solution="new",
            ),
        )
    )
    solution_note, rubric_note = detail(client, form_id)["open_notes"]

    applied: Json = client.post(url=f"/api/exercise-notes/{rubric_note['id']}/apply").json()
    assert [c["max_points"] for c in draft_of(applied)["rubric"]["criteria"]] == [2, 2]
    assert applied["rubric_problems"] == []
    assert [n["about"] for n in applied["open_notes"]] == ["solution"]
    again: Response = client.post(url=f"/api/exercise-notes/{rubric_note['id']}/apply")
    assert (again.status_code, again.json()["code"]) == (409, "note_resolved")

    undone: Json = client.post(url=f"/api/exercise-notes/{rubric_note['id']}/reopen").json()
    assert [c["max_points"] for c in draft_of(undone)["rubric"]["criteria"]] == [2, 1]
    assert len(undone["open_notes"]) == 2

    applied = client.post(url=f"/api/exercise-notes/{solution_note['id']}/apply").json()
    assert applied["sample_solution"] == "new"
    undone = client.post(url=f"/api/exercise-notes/{solution_note['id']}/reopen").json()
    assert undone["sample_solution"] == "old"

    dismissed: Json = client.post(url=f"/api/exercise-notes/{solution_note['id']}/dismiss").json()
    assert (dismissed["sample_solution"], dismissed["open_note_count"]) == ("old", 1)
    undone = client.post(url=f"/api/exercise-notes/{solution_note['id']}/reopen").json()
    assert undone["open_note_count"] == 2


def test_a_note_without_a_fix_can_only_be_dismissed(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run(Scripted(found(item("1", sample_solution="x")), drafted(task_findings="Unklar.")))
    [note] = detail(client, form_id)["open_notes"]
    assert (note["about"], note["suggested_task"]) == ("task", None)

    response: Response = client.post(url=f"/api/exercise-notes/{note['id']}/apply")

    assert (response.status_code, response.json()["code"]) == (409, "note_without_fix")
    assert client.post(url=f"/api/exercise-notes/{note['id']}/dismiss").status_code == 200


def test_problems_of_the_ais_own_rubric_are_sent_back_once(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None], session: Session
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    ai = Scripted(
        found(item("1")),
        drafted(sample_solution="x", rubric=rubric(2, 1)),  # 3 of 4 points
        drafted(sample_solution="y", rubric=rubric(2, 2)),
    )

    run(ai)

    retry = ai.requests[2].blocks[-1]
    assert isinstance(retry, TextBlock)
    assert "The criteria add up to 3 points, not 4" in retry.text
    exercise: Json = detail(client, form_id)
    assert exercise["open_notes"][0]["suggested_solution"] == "y"
    assert exercise["rubric_problems"] == []
    statuses = session.scalars(
        statement=select(LLMCall.status)
        .where(LLMCall.purpose == "exam_import_draft")
        .order_by(LLMCall.id)
    ).all()
    assert list(statuses) == ["invalid", "ok"]


def test_a_rubric_with_problems_is_still_used_on_the_second_try(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run(
        Scripted(
            found(item("1")),
            drafted(sample_solution="x", rubric=rubric(2, 1)),
            drafted(sample_solution="x", rubric=rubric(1, 1)),
        )
    )

    exercise: Json = detail(client, form_id)

    assert exercise["ai_draft"] == "done"
    assert [p["code"] for p in exercise["rubric_problems"]] == ["points_dont_add_up"]


def test_a_failed_exercise_is_marked_and_can_be_redone(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run(Scripted(found(item("1")), GraderError("timeout"), drafted(rubric=rubric())))
    record: Json = the_import(client, form_id)
    assert record["draft_job"]["status"] == "done"  # the job goes on: the exercise is marked
    exercise: Json = detail(client, form_id)
    assert exercise["ai_draft"] == "failed"
    assert draft_of(exercise)["origin"] == "structured"

    response: Response = client.post(url=f"/api/imports/{record['id']}/drafts")
    assert response.status_code == 200
    assert response.json()["draft_job"]["status"] == "queued"
    again: Response = client.post(url=f"/api/imports/{record['id']}/drafts")
    assert (again.status_code, again.json()["code"]) == (409, "import_running")
    run(Scripted(drafted(sample_solution="x")))

    assert detail(client, form_id)["ai_draft"] == "done"
    nothing: Response = client.post(url=f"/api/imports/{record['id']}/drafts")
    assert (nothing.status_code, nothing.json()["code"]) == (409, "import_nothing_to_redo")


def test_what_the_teacher_changed_meanwhile_is_kept(
    client: TestClient,
    form_id: int,
    sessions: sessionmaker[Session],
    data_dir: DataDir,
    run: Callable[[GraderBackend], None],
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    worker = JobWorker(
        context=JobContext(
            session_factory=sessions, data_dir=data_dir, preparer=Scripted(found(item("1")))
        ),
        handlers={exam_import.IMPORT_JOB: ImportExercises()},
    )
    assert worker.run_next()  # pass 1 only
    exercise: Json = detail(client, form_id)
    mine: Json = rubric(4) | {
        "follow_on_errors": "",
        "criteria": [{"id": "mine", "description": "Mine", "max_points": 4, "levels": []}],
    }
    assert client.put(url=f"/api/exercises/{exercise['id']}/rubric-draft", json=mine).is_success
    body: Json = {
        k: exercise[k]
        for k in ("label", "title", "task", "max_points", "point_step", "sample_solution")
    } | {"sample_solution": "Meine Lösung"}
    assert client.put(url=f"/api/exercises/{exercise['id']}", json=body).is_success

    run(Scripted(drafted(sample_solution="AI")))

    exercise = detail(client, form_id)
    assert [c["id"] for c in draft_of(exercise)["rubric"]["criteria"]] == ["mine"]
    assert (exercise["sample_solution"], exercise["solution_by_ai"]) == ("Meine Lösung", False)
    notes: list[Json] = exercise["open_notes"]
    assert [n["about"] for n in notes] == ["rubric"]  # the solution counted as given
    assert notes[0]["text"].startswith("Die KI hat einen Bewertungsraster entworfen.")
    assert [c["id"] for c in notes[0]["suggested_rubric"]["criteria"]] == ["c1", "c2"]


def test_a_reworded_task_is_suggested(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run(
        Scripted(
            found(item("1", sample_solution="x")),
            drafted(task_findings="Die Sprache fehlt.", corrected_task="Schreibe es in Java."),
        )
    )
    exercise: Json = detail(client, form_id)
    [note] = exercise["open_notes"]
    assert note["suggested_task"] == "Schreibe es in Java."

    applied: Json = client.post(url=f"/api/exercise-notes/{note['id']}/apply").json()
    assert applied["task"] == "Schreibe es in Java."
    undone: Json = client.post(url=f"/api/exercise-notes/{note['id']}/reopen").json()
    assert undone["task"] == exercise["task"]


def test_changing_the_written_solution_removes_its_mark(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run(Scripted(found(item("1")), drafted(sample_solution="AI")))
    [note] = detail(client, form_id)["open_notes"]
    exercise: Json = client.post(url=f"/api/exercise-notes/{note['id']}/apply").json()
    assert (exercise["sample_solution"], exercise["solution_by_ai"]) == ("AI", True)
    undone: Json = client.post(url=f"/api/exercise-notes/{note['id']}/reopen").json()
    assert (undone["sample_solution"], undone["solution_by_ai"]) == ("", False)
    exercise = client.post(url=f"/api/exercise-notes/{note['id']}/apply").json()
    body: Json = {
        k: exercise[k]
        for k in ("label", "title", "task", "max_points", "point_step", "sample_solution")
    }
    assert client.put(url=f"/api/exercises/{exercise['id']}", json=body).json()["solution_by_ai"]

    changed: Json = client.put(
        url=f"/api/exercises/{exercise['id']}", json=body | {"sample_solution": "AI, checked"}
    ).json()

    assert changed["solution_by_ai"] is False


def test_removing_an_import_cancels_its_waiting_drafts(
    client: TestClient,
    form_id: int,
    sessions: sessionmaker[Session],
    data_dir: DataDir,
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    worker = JobWorker(
        context=JobContext(
            session_factory=sessions, data_dir=data_dir, preparer=Scripted(found(item("1")))
        ),
        handlers={exam_import.IMPORT_JOB: ImportExercises()},
    )
    assert worker.run_next()
    record: Json = the_import(client, form_id)
    assert record["draft_job"]["status"] == "queued"

    assert client.delete(url=f"/api/imports/{record['id']}").status_code == 204

    job: Json = client.get(url=f"/api/jobs/{record['draft_job']['id']}").json()
    assert job["status"] == "cancelled"


# ---- Drafts the teacher asks for (step 5d) ----


def test_an_exercise_made_by_hand_is_drafted_from_the_teachers_text(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None], session: Session
) -> None:
    made: Json = create_exercise(client, form_id, points=4, task="Gib 1 bis 10 aus.")
    ai = Scripted(drafted(rubric=rubric(3, 1), sample_solution="x"))

    started: Response = client.post(
        url=f"/api/exercises/{made['id']}/ai-draft", json={"scheme": "3 P Schleife, 1 P Ausgabe"}
    )
    assert started.json()["ai_draft"] == "waiting"
    again: Response = client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    assert (again.status_code, again.json()["code"]) == (409, "draft_running")
    run(ai)

    exercise: Json = client.get(url=f"/api/exercises/{made['id']}").json()
    assert exercise["ai_draft"] == "done"
    version: Json = draft_of(exercise)
    assert version["origin"] == "drafted_from_text"
    assert [c["max_points"] for c in version["rubric"]["criteria"]] == [3, 1]
    [text] = [b for b in ai.requests[0].blocks if isinstance(b, TextBlock)][:1]
    assert "3 P Schleife, 1 P Ausgabe" in text.text  # given as the marking scheme
    assert not any(isinstance(b, ImageBlock) for b in ai.requests[0].blocks)  # no pages
    purposes = session.scalars(statement=select(LLMCall.purpose)).all()
    assert list(purposes) == ["rubric_draft"]


def test_a_rubric_the_teacher_wrote_is_kept_and_the_ais_comes_as_a_note(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    made: Json = create_exercise(client, form_id, points=4)
    mine: Json = rubric(4) | {"notes": "Meine Notiz"}
    assert client.put(url=f"/api/exercises/{made['id']}/rubric-draft", json=mine).status_code == 200
    client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    run(Scripted(drafted(sample_solution="x")))

    exercise: Json = client.get(url=f"/api/exercises/{made['id']}").json()
    assert draft_of(exercise)["rubric"]["notes"] == "Meine Notiz"
    [note] = [n for n in exercise["open_notes"] if n["about"] == "rubric"]
    assert [c["max_points"] for c in note["suggested_rubric"]["criteria"]] == [2, 2]


def test_every_empty_rubric_of_a_form_is_drafted(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    first: Json = create_exercise(client, form_id, points=4)
    second: Json = create_exercise(client, form_id, points=4)
    client.put(url=f"/api/exercises/{second['id']}/rubric-draft", json=rubric(4))

    exam_id: int = int(client.get(url=f"/api/exercises/{first['id']}").json()["exam_id"])

    def empty() -> list[bool]:
        [form] = client.get(url=f"/api/exams/{exam_id}").json()["forms"]
        return [exercise["rubric_empty"] for exercise in form["exercises"]]

    assert empty() == [True, False]
    started: Response = client.post(url=f"/api/forms/{form_id}/ai-drafts")
    assert started.json() == {"count": 1}
    run(Scripted(drafted(sample_solution="x")))

    assert client.get(url=f"/api/exercises/{first['id']}").json()["ai_draft"] == "done"
    assert client.get(url=f"/api/exercises/{second['id']}").json()["ai_draft"] is None
    assert empty() == [False, False]
    nothing: Response = client.post(url=f"/api/forms/{form_id}/ai-drafts")
    assert (nothing.status_code, nothing.json()["code"]) == (409, "nothing_to_draft")


def test_a_requested_draft_that_fails_twice_is_marked_failed(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    made: Json = create_exercise(client, form_id, points=4)
    client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    run(Scripted(GraderError("broken"), GraderError("broken")))

    assert client.get(url=f"/api/exercises/{made['id']}").json()["ai_draft"] == "failed"
    retried: Response = client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    assert retried.json()["ai_draft"] == "waiting"


def test_a_draft_whose_job_fails_doesnt_wait_forever(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    """Not logged in: the job fails. The exercise then shows "failed", not "AI drafting", and
    the teacher can ask again."""
    made: Json = create_exercise(client, form_id, points=4)
    client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    run(Scripted(GraderUnavailableError("Not logged in")))

    assert client.get(url=f"/api/exercises/{made['id']}").json()["ai_draft"] == "failed"
    retried: Response = client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    assert retried.json()["ai_draft"] == "waiting"


def test_a_draft_whose_job_was_cancelled_can_be_asked_for_again(
    client: TestClient, form_id: int
) -> None:
    first: Json = create_exercise(client, form_id, points=4)
    second: Json = create_exercise(client, form_id, points=4)
    assert client.post(url=f"/api/forms/{form_id}/ai-drafts").json() == {"count": 2}
    exam_id: int = int(first["exam_id"])
    [job] = client.get(url="/api/jobs", params={"exam_id": exam_id}).json()
    assert client.post(url=f"/api/jobs/{job['id']}/cancel").status_code == 200

    [form] = client.get(url=f"/api/exams/{exam_id}").json()["forms"]
    assert [e["ai_draft"] for e in form["exercises"]] == ["failed", "failed"]
    again: Response = client.post(url=f"/api/forms/{form_id}/ai-drafts")
    assert again.json() == {"count": 2}
    assert client.get(url=f"/api/exercises/{second['id']}").json()["ai_draft"] == "waiting"


def test_undoing_a_rubric_fix_on_a_confirmed_rubric_leaves_no_draft(
    client: TestClient, form_id: int, run: Callable[[GraderBackend], None]
) -> None:
    made: Json = create_exercise(client, form_id, points=4)
    client.put(url=f"/api/exercises/{made['id']}/rubric-draft", json=rubric(4))
    assert client.post(url=f"/api/exercises/{made['id']}/rubric-draft/confirm").status_code == 200
    client.post(url=f"/api/exercises/{made['id']}/ai-draft", json={})
    run(Scripted(drafted(sample_solution="x")))
    exercise: Json = client.get(url=f"/api/exercises/{made['id']}").json()
    [note] = [n for n in exercise["open_notes"] if n["about"] == "rubric"]

    applied: Json = client.post(url=f"/api/exercise-notes/{note['id']}/apply").json()
    assert [v["confirmed_at"] is None for v in applied["rubric_versions"]] == [False, True]
    undone: Json = client.post(url=f"/api/exercise-notes/{note['id']}/reopen").json()
    assert [v["confirmed_at"] is None for v in undone["rubric_versions"]] == [False]
