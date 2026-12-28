"""The AI import of exercises (pass 1) through the API, with a scripted AI."""

import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from tests.helpers import (
    create_class,
    create_course,
    create_exam,
    create_exercise,
    create_module,
    picture,
)
from trace_app.db.base import utc_now
from trace_app.db.models.grading import LLMCall
from trace_app.db.models.job import Job
from trace_app.jobs.exam_import import ImportExercises
from trace_app.jobs.handler import JobContext
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderError,
    UsageLimitError,
)
from trace_app.llm.fake import MODEL, FakeBackend
from trace_app.services import exam_import
from trace_app.storage.data_dir import DataDir

EXAM: Path = Path(__file__).parents[1] / "fixtures" / "exams" / "test1.pdf"

type Json = dict[str, Any]


class Scripted:
    """Answers the import with the given results in turn (an exception is raised)."""

    name: str = "fake"

    def __init__(self, *answers: Json | Exception) -> None:
        self.answers: list[Json | Exception] = list(answers)
        self.requests: list[AiRequest] = []

    def grade(self, request: GradeRequest) -> GradeReply:
        raise GraderError("not for importing")

    def ask(self, request: AiRequest) -> GradeReply:
        self.requests.append(request)
        answer: Json | Exception = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return GradeReply(output=answer, raw=json.dumps(answer), model="scripted-1")


def found(*exercises: Json, notes: list[str] | None = None) -> Json:
    return {"exercises": list(exercises), "notes": notes or []}


def exercise(label: str = "1", **fields: Any) -> Json:  # noqa: ANN401 -- JSON
    return {
        "label": label,
        "title": "",
        "task": f"Task {label}",
        "max_points": 4,
        "points_printed": True,
        "sample_solution": "",
        "rubric_text": "",
        "pages": [1],
        "figures": [],
    } | fields


@pytest.fixture
def form_id(client: TestClient) -> int:
    course_id: int = create_course(
        client, class_id=create_class(client), module_id=create_module(client), term="2026/27"
    )
    exam_id: int = create_exam(client, course_id)
    return int(client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["id"])


@pytest.fixture
def run_import(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> Callable[[GraderBackend], None]:
    """Runs every waiting import to its end (or pause), in this thread."""

    def run(preparer: GraderBackend) -> None:
        worker = JobWorker(
            context=JobContext(session_factory=sessions, data_dir=data_dir, preparer=preparer),
            handlers={exam_import.IMPORT_JOB: ImportExercises()},
        )
        while worker.run_next():
            pass

    return run


def upload(client: TestClient, form_id: int, *files: tuple[str, bytes]) -> Response:
    return client.post(
        url=f"/api/forms/{form_id}/imports",
        files=[("files", (name, data)) for name, data in files],
    )


def pdf() -> tuple[str, bytes]:
    return ("Test 1.pdf", EXAM.read_bytes())


def exercises_of(client: TestClient, form_id: int) -> list[Json]:
    exam_id: int = int(imports_of(client, form_id)[0]["job"]["exam_id"])
    forms: list[Json] = client.get(url=f"/api/exams/{exam_id}").json()["forms"]
    return next(form for form in forms if form["id"] == form_id)["exercises"]


def imports_of(client: TestClient, form_id: int) -> list[Json]:
    response: Response = client.get(url=f"/api/forms/{form_id}/imports")
    assert response.status_code == 200
    return response.json()


def test_the_fake_imports_the_test_exam(
    client: TestClient,
    form_id: int,
    run_import: Callable[[GraderBackend], None],
    session: Session,
    data_dir: DataDir,
) -> None:
    response: Response = upload(client, form_id, pdf(), ("exam.tex", b"\\section{Aufgabe 1}"))
    assert response.status_code == 201, response.json()
    started: Json = response.json()
    assert started["files"] == [
        {"name": "Test 1.pdf", "kind": "pdf", "pages": 3, "bytes": EXAM.stat().st_size},
        {"name": "exam.tex", "kind": "text", "pages": 0, "bytes": 19},
    ]
    assert started["job"]["status"] == "queued"
    assert (started["finished_at"], started["exercise_ids"]) == (None, [])
    assert data_dir.import_file(started["id"], 1, "pdf").read_bytes() == EXAM.read_bytes()

    run_import(FakeBackend())

    [done] = imports_of(client, form_id)
    assert done["job"]["status"] == "done"
    assert done["finished_at"] is not None
    assert done["model"] == MODEL
    exercises: list[Json] = exercises_of(client, form_id)
    assert [(e["label"], e["title"], e["max_points"]) for e in exercises] == [
        ("1", "Variablen und Ausgabe", 4),
        ("2", "Methode mit Bedingung", 5),
        ("3", "Summe mit einer Schleife", 6),
    ]
    assert done["exercise_ids"] == [e["id"] for e in exercises]
    assert all(e["needs_check"] and not e["points_by_ai"] for e in exercises)
    assert all(e["import_id"] == done["id"] and e["has_draft"] for e in exercises)
    [call] = session.scalars(statement=select(LLMCall)).all()
    assert (call.purpose, call.prompt_version, call.status, call.pseudonyms) == (
        "exam_import",
        "exam_import_v1",
        "ok",
        [],
    )
    assert call.exercise_id is None


def test_imported_exercises_come_after_the_forms_own(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> None:
    create_exercise(client, form_id, points=2, label="1")
    create_exercise(client, form_id, points=2, label="Bonus")
    assert upload(client, form_id, pdf()).status_code == 201
    ai = Scripted(
        found(
            exercise("1"),
            exercise("", title="Ohne Nummer"),
            exercise("3", max_points=3.3, points_printed=False),
            exercise("4", max_points=4.25),
            notes=["Seite 2 ist abgeschnitten.", " "],
        )
    )

    run_import(ai)

    exercises: list[Json] = exercises_of(client, form_id)
    assert [(e["label"], e["max_points"], e["point_step"]) for e in exercises] == [
        ("1", 2, 0.5),
        ("Bonus", 2, 0.5),
        ("2", 4, 0.5),  # "1" was taken
        ("3", 4, 0.5),  # no label printed: the next free number
        ("4", 3.5, 0.5),  # proposed points, rounded to the step
        ("5", 4.25, 0.25),  # "4" was taken by now; printed points set the step
    ]
    assert [e["points_by_ai"] for e in exercises[2:]] == [False, False, True, False]
    [done] = imports_of(client, form_id)
    taken = {"code": "label_taken", "text": "", "text_html": "", "name": ""}
    assert done["notes"] == [
        {
            "code": "ai",
            "text": "Seite 2 ist abgeschnitten.",
            "text_html": "<p>Seite 2 ist abgeschnitten.</p>\n",
            "label": "",
            "now": "",
            "name": "",
        },
        {**taken, "label": "1", "now": "2"},
        {**taken, "label": "3", "now": "4"},
        {**taken, "label": "4", "now": "5"},
    ]


def test_figures_are_cut_from_their_page(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None], data_dir: DataDir
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    box: Json = {"left": 0.1, "top": 0.05, "right": 0.9, "bottom": 0.2}
    figures: list[Json] = [
        {"name": "Kopf Zeile", "description": "", "page": 2, "box": box, "picture": 0}
    ]
    task: str = "Siehe ![Kopf](figure:Kopf Zeile)."
    run_import(Scripted(found(exercise("1", task=task, figures=figures))))

    [imported] = exercises_of(client, form_id)
    detail: Json = client.get(url=f"/api/exercises/{imported['id']}").json()
    assert detail["task"] == "Siehe ![Kopf](figure:kopf-zeile)."  # follows the valid name
    [head] = detail["figures"]
    assert (head["name"], head["origin"], head["pixel_ratio"]) == ("kopf-zeile", "imported", 2)
    # Cut at 200 dpi from the area and its margin of 1.5 % on every side, at most.
    a4: tuple[float, float] = (210 / 25.4 * 200, 297 / 25.4 * 200)
    assert 0 < head["width"] <= round(0.83 * a4[0])
    assert 0 < head["height"] <= round(0.18 * a4[1])
    assert client.get(url=head["url"]).status_code == 200


def test_a_result_that_fails_twice_fails_the_import(
    client: TestClient,
    form_id: int,
    run_import: Callable[[GraderBackend], None],
    session: Session,
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    ai = Scripted(found(exercise(pages=[9])), found())

    run_import(ai)

    [failed] = imports_of(client, form_id)
    assert failed["job"]["status"] == "failed"
    assert failed["job"]["error"] == "The AI's result couldn't be used: No exercise was returned"
    assert (failed["finished_at"], failed["exercise_ids"]) == (None, [])
    retry = ai.requests[1].blocks[-1]
    assert "Exercise 1 (1): pages must be between 1 and 3" in getattr(retry, "text", "")
    calls = session.scalars(statement=select(LLMCall).order_by(LLMCall.id)).all()
    assert [(c.attempt, c.status) for c in calls] == [(1, "invalid"), (2, "invalid")]


def test_a_failed_call_is_tried_once_more(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run_import(Scripted(GraderError("timeout"), found(exercise())))
    assert [e["label"] for e in exercises_of(client, form_id)] == ["1"]


def test_the_usage_limit_pauses_the_import(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run_import(Scripted(UsageLimitError(resume_after=utc_now() + timedelta(hours=2))))
    [paused] = imports_of(client, form_id)
    assert (paused["job"]["status"], paused["job"]["pause_reason"]) == ("paused", "usage_limit")


def test_removing_an_import_removes_its_exercises_and_files(
    client: TestClient,
    form_id: int,
    run_import: Callable[[GraderBackend], None],
    data_dir: DataDir,
) -> None:
    own: Json = create_exercise(client, form_id, points=2, label="A")
    started: Json = upload(client, form_id, pdf()).json()
    run_import(FakeBackend())

    assert client.delete(url=f"/api/imports/{started['id']}").status_code == 204

    assert [e["id"] for e in exercises_of_exam(client, own["exam_id"])] == [own["id"]]
    assert not data_dir.import_folder(started["id"]).exists()
    assert client.get(url=f"/api/imports/{started['id']}").status_code == 404


def exercises_of_exam(client: TestClient, exam_id: int) -> list[Json]:
    return client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["exercises"]


def test_a_waiting_import_is_cancelled_a_running_one_waits(
    client: TestClient, form_id: int, session: Session
) -> None:
    first: Json = upload(client, form_id, pdf()).json()
    second: Response = upload(client, form_id, pdf())
    assert second.status_code == 409
    assert second.json()["code"] == "import_running"

    session.execute(statement=update(Job).values(status="running"))
    session.commit()
    refused: Response = client.delete(url=f"/api/imports/{first['id']}")
    assert (refused.status_code, refused.json()["code"]) == (409, "import_running")

    session.execute(statement=update(Job).values(status="queued"))
    session.commit()
    assert client.delete(url=f"/api/imports/{first['id']}").status_code == 204
    assert session.scalars(statement=select(Job.status)).all() == ["cancelled"]
    session.commit()  # ends the read, so the upload can write
    assert upload(client, form_id, pdf()).status_code == 201


@pytest.mark.parametrize(
    ("file", "code"),
    [
        (("exam.doc", b"x"), "import_file_kind"),
        (("exam.pdf", b"%PDF-1.7 broken"), "import_file_unreadable"),
        (("shot.png", b"not a picture"), "import_file_unreadable"),
    ],
)
def test_files_the_import_cant_use_are_refused(
    client: TestClient, form_id: int, data_dir: DataDir, file: tuple[str, bytes], code: str
) -> None:
    response: Response = upload(client, form_id, pdf(), file)
    assert (response.status_code, response.json()["code"]) == (409, code)
    assert imports_of(client, form_id) == []
    assert not data_dir.imports.exists() or not any(data_dir.imports.iterdir())


def test_too_many_pages(client: TestClient, form_id: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exam_import, "MAX_PAGES", 5)
    response: Response = upload(client, form_id, pdf(), pdf())
    assert (response.status_code, response.json()["code"]) == (409, "import_too_many_pages")


def test_opening_and_saving_clear_the_marks(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> None:
    assert upload(client, form_id, pdf()).status_code == 201
    run_import(Scripted(found(exercise(max_points=3, points_printed=False), exercise("2"))))
    first, second = exercises_of(client, form_id)

    opened: Json = client.post(url=f"/api/exercises/{first['id']}/checked").json()
    assert (opened["needs_check"], opened["points_by_ai"]) == (False, True)

    body: Json = {
        "label": "1",
        "title": None,
        "task": "Task 1",
        "max_points": 3,
        "point_step": 0.5,
        "sample_solution": "",
    }
    saved: Json = client.put(url=f"/api/exercises/{first['id']}", json=body).json()
    assert (saved["needs_check"], saved["points_by_ai"]) == (False, False)
    assert client.get(url=f"/api/exercises/{second['id']}").json()["needs_check"] is True


def imported_figure(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> tuple[int, Json]:
    """One exercise with one figure cut from page 2; its id and the figure."""
    assert upload(client, form_id, pdf()).status_code == 201
    box: Json = {"left": 0.1, "top": 0.05, "right": 0.9, "bottom": 0.2}
    figures: list[Json] = [{"name": "kopf", "description": "", "page": 2, "box": box, "picture": 0}]
    run_import(Scripted(found(exercise("1", task="![](figure:kopf)", figures=figures))))
    [imported] = exercises_of(client, form_id)
    [figure] = client.get(url=f"/api/exercises/{imported['id']}").json()["figures"]
    return int(imported["id"]), figure


def test_an_imported_figure_remembers_its_page_and_area(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> None:
    _, figure = imported_figure(client, form_id, run_import)
    assert figure["recuttable"] is True

    source: Json = client.get(url=f"/api/figures/{figure['id']}/source").json()
    assert (source["page"], source["page_count"]) == (2, 3)
    area: Json = source["area"]  # trimmed to the ink, within the area and its margin
    assert 0.085 <= area["left"] < area["right"] <= 0.915
    assert 0.035 <= area["top"] < area["bottom"] <= 0.215
    page: Response = client.get(url=f"/api/figures/{figure['id']}/source/pages/1")
    assert (page.status_code, page.headers["content-type"]) == (200, "image/png")


def test_a_figure_is_cut_again_as_drawn(
    client: TestClient, form_id: int, run_import: Callable[[GraderBackend], None]
) -> None:
    exercise_id, figure = imported_figure(client, form_id, run_import)
    drawn: Json = {"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.5}

    response: Response = client.put(
        url=f"/api/figures/{figure['id']}/source", json={"page": 1, "area": drawn}
    )

    assert response.status_code == 200
    [recut] = response.json()["figures"]
    assert (recut["name"], recut["origin"], recut["pixel_ratio"]) == ("kopf", "imported", 2)
    assert recut["url"] != figure["url"]
    source: Json = client.get(url=f"/api/figures/{figure['id']}/source").json()
    assert source["page"] == 1
    area: Json = source["area"]  # the white margins trimmed, never past what was drawn
    pixel: float = 0.001  # on whole pixels
    assert 0.1 - pixel <= area["left"] < area["right"] <= 0.9 + pixel
    assert 0.1 - pixel <= area["top"] < area["bottom"] <= 0.5 + pixel
    assert area != drawn  # page 1 has white around its text
    assert client.get(url=f"/api/exercises/{exercise_id}").json()["task"] == "![](figure:kopf)"


@pytest.mark.parametrize(
    ("page", "area", "code"),
    [
        (4, {"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.5}, "figure_page_invalid"),
        (1, {"left": 0.5, "top": 0.1, "right": 0.505, "bottom": 0.5}, "figure_area_invalid"),
        (1, {"left": 0.9, "top": 0.1, "right": 0.1, "bottom": 0.5}, "figure_area_invalid"),
    ],
)
def test_a_recut_needs_a_page_and_an_area(
    client: TestClient,
    form_id: int,
    run_import: Callable[[GraderBackend], None],
    page: int,
    area: Json,
    code: str,
) -> None:
    _, figure = imported_figure(client, form_id, run_import)
    response: Response = client.put(
        url=f"/api/figures/{figure['id']}/source", json={"page": page, "area": area}
    )
    assert (response.status_code, response.json()["code"]) == (409, code)


def test_a_figure_added_by_hand_cant_be_cut_again(client: TestClient, form_id: int) -> None:
    created: Json = create_exercise(client, form_id)
    added: Response = client.post(
        url=f"/api/exercises/{created['id']}/figures",
        files={"file": ("a.png", picture(), "image/png")},
        data={"origin": "upload"},
    )
    figure: Json = added.json()["figure"]
    assert figure["recuttable"] is False
    response: Response = client.get(url=f"/api/figures/{figure['id']}/source")
    assert (response.status_code, response.json()["code"]) == (409, "figure_without_source")
