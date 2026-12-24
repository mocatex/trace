"""Saving and loading the regions of an exam's forms (M5 step 2)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import exam_with_scans_started, scans_of, upload_scans
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.region import Region

type Json = Any


class Exam:
    """An exam with three exercises (each variant), its scans started and one copy uploaded
    (3 pages per copy)."""

    def __init__(self, client: TestClient, scan_sets: ScanSets, variants: bool = False) -> None:
        self.id: int = exam_with_scans_started(client, students=3, variants=variants, exercises=3)
        folder, _ = scan_sets("singles")
        uploaded: Response = upload_scans(
            client, self.id, [folder / "Keller_Ben.pdf"], kind="per_student", form_id=None
        )
        assert uploaded.status_code == 201, uploaded.json()
        exam: Json = client.get(url=f"/api/exams/{self.id}").json()
        self.forms: list[int] = [form["id"] for form in exam["forms"]]
        self.exercises: list[list[int]] = [
            [exercise["id"] for exercise in form["exercises"]] for form in exam["forms"]
        ]


@pytest.fixture
def exam(client: TestClient, scan_sets: ScanSets) -> Exam:
    return Exam(client, scan_sets)


def answer(exercise_id: int, page: int = 1, y: float = 0.3, **fields: Any) -> Json:  # noqa: ANN401
    return {
        "kind": "answer",
        "exercise_id": exercise_id,
        "page": page,
        "x": 0.1,
        "y": y,
        "width": 0.8,
        "height": 0.4,
    } | fields


def mask(page: int = 1, **fields: Any) -> Json:  # noqa: ANN401
    return {"kind": "mask", "page": page, "x": 0.1, "y": 0.12, "width": 0.5, "height": 0.05} | (
        fields
    )


def save(client: TestClient, form_id: int, regions: list[Json]) -> Response:
    return client.put(url=f"/api/forms/{form_id}/regions", json={"regions": regions})


def regions_of(client: TestClient, exam_id: int) -> list[Json]:
    response: Response = client.get(url=f"/api/exams/{exam_id}/regions")
    assert response.status_code == 200
    return response.json()["regions"]


def test_a_template_is_saved_as_a_whole_and_kept_regions_keep_their_id(
    client: TestClient, session: Session, exam: Exam
) -> None:
    first, second, third = exam.exercises[0]
    saved: Response = save(client, exam.forms[0], [answer(first), mask()])
    assert saved.status_code == 200, saved.json()
    assert saved.json()["margin_pixels"] == 39
    kept, name = saved.json()["regions"]
    assert (kept["kind"], kept["exercise_id"], kept["page"]) == ("answer", first, 1)
    assert (name["kind"], name["exercise_id"]) == ("mask", None)

    # Moved, the mask deleted, two answers added: the moved one keeps its id.
    changed: Response = save(
        client,
        exam.forms[0],
        [answer(first, y=0.35, id=kept["id"]), answer(second, page=2), answer(third, page=3)],
    )
    assert changed.status_code == 200
    regions: list[Json] = regions_of(client, exam.id)
    assert [(r["id"] == kept["id"], r["page"], r["y"]) for r in regions] == [
        (True, 1, 0.35),
        (False, 2, 0.3),
        (False, 3, 0.3),
    ]

    unchanged: Response = save(client, exam.forms[0], [{**r} for r in regions])
    assert unchanged.status_code == 200  # nothing changed: nothing recorded (below)

    events: list[AuditEvent] = list(
        session.scalars(
            statement=select(AuditEvent)
            .where(AuditEvent.action == "regions_saved")
            .order_by(AuditEvent.id)
        )
    )
    assert [e.payload for e in events] == [
        {"added": 2, "changed": 0, "deleted": 0},
        {"added": 2, "changed": 1, "deleted": 1},
    ]
    assert {e.exam_id for e in events} == {exam.id}


def test_a_copys_replacement_stays_when_its_template_region_moves_and_goes_with_it(
    client: TestClient, session: Session, exam: Exam, run_jobs: Callable[[], None]
) -> None:
    (template,) = save(client, exam.forms[0], [answer(exam.exercises[0][0])]).json()["regions"]
    run_jobs()  # the copy exists once its pages are prepared
    scans: Json = scans_of(client, exam.id)
    copy_id = int(scans["copies"][0]["id"])
    session.add(
        instance=Region(
            form_id=exam.forms[0],
            submission_id=copy_id,
            replaces_id=template["id"],
            exercise_id=exam.exercises[0][0],
            kind="answer",
            page=1,
            x=0.1,
            y=0.32,
            width=0.8,
            height=0.4,
        )
    )
    session.commit()

    save(client, exam.forms[0], [{**template, "height": 0.45}])
    replaced_by_copy: int | None = session.scalar(
        statement=select(Region.replaces_id).where(Region.submission_id.is_not(None))
    )
    session.rollback()  # ends the read, which holds the write lock (BEGIN IMMEDIATE)
    assert replaced_by_copy == template["id"]
    assert regions_of(client, exam.id)[0]["height"] == 0.45  # only template regions are listed

    save(client, exam.forms[0], [])
    assert list(session.scalars(statement=select(Region))) == []  # the replacement went too


def test_a_region_deleted_meanwhile_is_a_conflict(client: TestClient, exam: Exam) -> None:
    (region,) = save(client, exam.forms[0], [answer(exam.exercises[0][0])]).json()["regions"]
    save(client, exam.forms[0], [])  # e.g. in another tab
    response: Response = save(client, exam.forms[0], [{**region, "y": 0.4}])
    assert response.status_code == 409
    assert response.json()["code"] == "regions_changed"
    twice: Response = save(client, exam.forms[0], [answer(exam.exercises[0][0])] * 2)
    assert twice.status_code == 200  # two new regions for one exercise are fine


def test_a_template_region_lies_on_a_page_of_a_copy(client: TestClient, exam: Exam) -> None:
    response: Response = save(client, exam.forms[0], [answer(exam.exercises[0][0], page=4)])
    assert response.status_code == 409
    assert response.json()["code"] == "region_page_outside"


@pytest.mark.parametrize(
    "region",
    [
        mask(exercise_id=1),  # a mask names no exercise
        {**mask(), "kind": "answer"},  # an answer names its exercise
        mask(x=0.9, width=0.2),  # over the right edge
        mask(height=0),
        mask(page=0),
    ],
)
def test_a_region_that_breaks_the_rules_is_refused(
    client: TestClient, exam: Exam, region: Json
) -> None:
    assert save(client, exam.forms[0], [region]).status_code == 422


def test_an_answer_names_an_exercise_of_its_own_form(
    client: TestClient, scan_sets: ScanSets
) -> None:
    exam = Exam(client, scan_sets, variants=True)
    response: Response = save(client, exam.forms[1], [answer(exam.exercises[0][0])])
    assert response.status_code == 409
    assert response.json()["code"] == "region_exercise_unknown"
    assert save(client, exam.forms[1], [answer(exam.exercises[1][0])]).status_code == 200


def test_regions_need_scans(client: TestClient) -> None:
    exam_id: int = exam_with_scans_started(client, students=1)
    exam: Json = client.get(url=f"/api/exams/{exam_id}").json()
    form_id = int(exam["forms"][0]["id"])
    response: Response = save(client, form_id, [mask()])
    assert response.status_code == 409
    assert response.json()["code"] == "regions_need_scans"

    assert client.post(url=f"/api/exams/{exam_id}/back-to-setup").status_code == 200
    assert save(client, form_id, [mask()]).json()["code"] == "scans_not_started"


def test_unknown_exams_and_forms(client: TestClient) -> None:
    assert client.get(url="/api/exams/999/regions").status_code == 404
    assert save(client, 999, []).status_code == 404


def test_the_exam_tells_how_far_its_scans_and_regions_are(
    client: TestClient, exam: Exam, run_jobs: Callable[[], None]
) -> None:
    def progress() -> Json:
        return client.get(url=f"/api/exams/{exam.id}").json()["progress"]

    assert progress() == {"copies": 0, "uploads_not_ready": 1, "exercises_without_region": 3}
    run_jobs()
    assert progress() == {"copies": 1, "uploads_not_ready": 0, "exercises_without_region": 3}
    first, second, _ = exam.exercises[0]
    # Two parts of one exercise count once; a mask counts for none.
    assert save(
        client, exam.forms[0], [answer(first, y=0.1), answer(first, y=0.55), mask()]
    ).is_success
    assert progress()["exercises_without_region"] == 2
    assert save(client, exam.forms[0], [answer(first), answer(second, page=2)]).is_success
    assert progress()["exercises_without_region"] == 1
