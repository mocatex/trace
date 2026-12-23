"""Figures of an exercise through the API (M2.4c)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from tests.helpers import (
    create_class,
    create_course,
    create_exam,
    create_exercise,
    create_module,
    new_id,
    picture,
)
from trace_app.config import Settings
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam
from trace_app.main import create_app

type Json = dict[str, Any]
"""An answer of the API."""


@pytest.fixture
def session(client: TestClient, engine: Engine) -> Iterator[Session]:
    with create_session_factory(engine=engine)() as session:
        yield session


@pytest.fixture
def exam_id(client: TestClient) -> int:
    course_id: int = create_course(
        client, class_id=create_class(client), module_id=create_module(client), term="2026/27"
    )
    return create_exam(client, course_id)


@pytest.fixture
def exercise(client: TestClient, exam_id: int) -> Json:
    form_id: int = new_id(created=client.get(url=f"/api/exams/{exam_id}").json()["forms"][0])
    return create_exercise(client, form_id, points=4, task="Zeichne das ERD.")


def add(
    client: TestClient,
    exercise: Json,
    data: bytes | None = None,
    file_name: str = "ERD Bibliothek.png",
    origin: str = "upload",
) -> Response:
    return client.post(
        url=f"/api/exercises/{exercise['id']}/figures",
        files={"file": (file_name, picture() if data is None else data, "image/png")},
        data={"origin": origin},
    )


def figure_files(settings: Settings) -> list[str]:
    folder: Path = settings.data_dir / "figures"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def test_an_added_figure_is_named_after_its_file_and_served(
    client: TestClient, exercise: Json, settings: Settings
) -> None:
    response: Response = add(client, exercise)
    assert response.status_code == 201
    figure: Any = response.json()["figure"]
    assert (figure["name"], figure["width"], figure["height"], figure["origin"]) == (
        "erd-bibliothek",
        40,
        20,
        "upload",
    )
    assert response.json()["exercise"]["figures"] == [figure]
    assert figure_files(settings) == [figure["file_name"]]

    served: Response = client.get(url=figure["url"])
    assert served.status_code == 200
    assert served.content == picture()
    assert served.headers["content-type"] == "image/png"
    assert "immutable" in served.headers["cache-control"]


def test_pasted_pictures_are_numbered_and_the_same_picture_is_stored_once(
    client: TestClient, exercise: Json, settings: Settings
) -> None:
    names: list[str] = [
        add(client, exercise, origin="pasted", file_name="image.png").json()["figure"]["name"]
        for _ in range(2)
    ]
    assert names == ["fig-1", "fig-2"]
    assert len(figure_files(settings)) == 1


def test_unplaced_figures_are_shown_at_the_end_of_the_task(
    client: TestClient, exercise: Json
) -> None:
    added: Any = add(client, exercise).json()
    figure: Any = added["figure"]
    assert figure["placed"] is False
    html: Any = added["exercise"]["task_html"]
    assert html.startswith("<p>Zeichne das ERD.</p>")
    assert f'<img class="figure" src="{figure["url"]}" alt="" width="40" height="20"' in html


def test_a_figure_placed_in_a_text_is_shown_there_only(client: TestClient, exercise: Json) -> None:
    add(client, exercise)
    edited: Any = client.put(
        url=f"/api/exercises/{exercise['id']}",
        json=_edit_body(exercise, sample_solution="Lösung: ![ERD](figure:erd-bibliothek)"),
    ).json()
    assert edited["figures"][0]["placed"] is True
    assert "<img" not in edited["task_html"]
    assert 'alt="ERD"' in edited["sample_solution_html"]


def test_retina_screenshots_are_shown_at_half_their_size(
    client: TestClient, exercise: Json
) -> None:
    added: Any = add(client, exercise, data=picture(width=400, height=200, dpi=144)).json()
    assert added["figure"]["pixel_ratio"] == 2
    assert 'width="200" height="100"' in added["exercise"]["task_html"]


def test_renaming_a_figure_renames_it_in_the_texts(client: TestClient, exercise: Json) -> None:
    figure: Any = add(client, exercise).json()["figure"]
    client.put(
        url=f"/api/exercises/{exercise['id']}",
        json=_edit_body(exercise, task="Sieh ![](figure:ERD-Bibliothek) an."),
    )
    renamed: Any = client.put(url=f"/api/figures/{figure['id']}", json={"name": " ERD "}).json()
    assert renamed["figures"][0]["name"] == "erd"
    assert renamed["task"] == "Sieh ![](figure:erd) an."


@pytest.mark.parametrize(
    argnames=("name", "code"),
    argvalues=[("fig-1", "figure_name_taken"), ("er d", "figure_name_invalid")],
)
def test_a_name_must_be_free_and_valid(
    client: TestClient, exercise: Json, name: str, code: str
) -> None:
    add(client, exercise, origin="pasted")
    figure: Any = add(client, exercise).json()["figure"]
    response: Response = client.put(url=f"/api/figures/{figure['id']}", json={"name": name})
    assert (response.status_code, response.json()["code"]) == (409, code)


def test_replacing_keeps_the_name_and_the_old_file_goes_at_the_next_start(
    client: TestClient, exercise: Json, settings: Settings
) -> None:
    old: Any = add(client, exercise).json()["figure"]
    replaced: Any = client.put(
        url=f"/api/figures/{old['id']}/picture",
        files={"file": ("neu.jpg", picture(width=60, image_format="JPEG"), "image/jpeg")},
    ).json()
    new: Any = replaced["figures"][0]
    assert (new["name"], new["media_type"], new["width"]) == (old["name"], "image/jpeg", 60)
    assert new["url"] != old["url"]
    assert figure_files(settings) == sorted([old["file_name"], new["file_name"]])

    client.__exit__()  # stop TRACE, start it again: unused pictures are removed at startup
    with TestClient(create_app(settings)) as restarted:
        assert figure_files(settings) == [new["file_name"]]
        assert restarted.get(url=old["url"]).status_code == 404


def test_a_deleted_figure_leaves_a_note_where_it_was_placed(
    client: TestClient, exercise: Json
) -> None:
    figure: Any = add(client, exercise).json()["figure"]
    client.put(
        url=f"/api/exercises/{exercise['id']}",
        json=_edit_body(exercise, task="![](figure:erd-bibliothek)"),
    )
    assert client.post(url="/api/figures/delete", json={"ids": [figure["id"]]}).status_code == 204
    after: Any = client.get(url=f"/api/exercises/{exercise['id']}").json()
    assert after["figures"] == []
    assert after["task_html"] == (
        '<p><span class="figure-missing">figure:erd-bibliothek</span></p>\n'
    )


def test_figure_changes_are_audited(client: TestClient, exercise: Json, session: Session) -> None:
    figure: Any = add(client, exercise).json()["figure"]
    client.put(url=f"/api/figures/{figure['id']}", json={"name": "erd"})
    client.put(url=f"/api/figures/{figure['id']}/picture", files={"file": ("x.png", picture(10))})
    client.post(url="/api/figures/delete", json={"ids": [figure["id"]]})
    events: list[tuple[str, object]] = [
        (e.action, e.payload)
        for e in session.scalars(
            statement=select(AuditEvent).where(AuditEvent.entity_type == "figure")
        )
    ]
    assert events == [
        ("created", {"name": "erd-bibliothek"}),
        ("renamed", {"from": "erd-bibliothek", "to": "erd"}),
        ("replaced", {"name": "erd"}),
        ("deleted", {"name": "erd"}),
    ]


def test_other_formats_are_refused(client: TestClient, exercise: Json) -> None:
    response: Response = add(client, exercise, data=picture(image_format="GIF"))
    assert (response.status_code, response.json()["code"]) == (409, "figure_format_not_supported")


def test_figures_change_until_grading_starts(
    client: TestClient, exercise: Json, exam_id: int, session: Session
) -> None:
    figure: Any = add(client, exercise).json()["figure"]
    session.execute(statement=update(table=Exam).values(status="ingest"))
    session.commit()
    renamed: Response = client.put(url=f"/api/figures/{figure['id']}", json={"name": "neu"})
    assert renamed.status_code == 200  # the scans have started: content can still change

    session.execute(statement=update(table=Exam).values(status="grading"))
    session.commit()
    responses: list[Response] = [
        add(client, exercise),
        client.put(url=f"/api/figures/{figure['id']}", json={"name": "neuer"}),
        client.post(url="/api/figures/delete", json={"ids": [figure["id"]]}),
    ]
    assert [(r.status_code, r.json()["code"]) for r in responses] == [(409, "exam_locked")] * 3


def test_a_new_variant_shares_the_figures(client: TestClient, exercise: Json, exam_id: int) -> None:
    figure: Any = add(client, exercise).json()["figure"]
    exam: Any = client.post(url=f"/api/exams/{exam_id}/variants", json={}).json()
    copied_id: int = new_id(created=exam["forms"][1]["exercises"][0])
    copied: Any = client.get(url=f"/api/exercises/{copied_id}").json()
    assert [(f["name"], f["file_name"]) for f in copied["figures"]] == [
        (figure["name"], figure["file_name"])
    ]


def test_the_preview_shows_the_exercise_s_figures(client: TestClient, exercise: Json) -> None:
    figure: Any = add(client, exercise).json()["figure"]
    text: str = "![](figure:erd-bibliothek)"
    with_figures: Any = client.post(
        url="/api/markdown", json={"text": text, "exercise_id": exercise["id"]}
    ).json()
    without: Any = client.post(url="/api/markdown", json={"text": text}).json()
    assert figure["url"] in with_figures["html"]
    assert "figure-missing" in without["html"]


@pytest.mark.parametrize(
    argnames="file_name",
    argvalues=["0" * 64 + ".png", "0" * 64 + ".gif", "db.sqlite", "..%2Fdb.sqlite", "x.png"],
)
def test_only_figure_pictures_can_be_fetched(client: TestClient, file_name: str) -> None:
    assert client.get(url=f"/api/figure-files/{file_name}").status_code == 404


def _edit_body(exercise: Json, **changes: object) -> dict[str, object]:
    fields = ("label", "title", "task", "max_points", "point_step", "sample_solution")
    return {key: exercise[key] for key in fields} | changes
