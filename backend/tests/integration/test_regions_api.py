"""Saving and loading the regions of an exam's forms (M5 step 2)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import answer, exam_with_scans_started, mask, name_box, scans_of, upload_scans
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
    assert regions_of(client, exam.id)[0]["height"] == 0.45  # the template comes first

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


def test_fewer_pages_per_copy_must_not_leave_template_regions_on_a_page_no_copy_has(
    client: TestClient, exam: Exam, run_jobs: Callable[[], None]
) -> None:
    run_jobs()  # the copy exists once its pages are prepared
    first, second, third = exam.exercises[0]
    drawn: list[Json] = [answer(first), answer(second, page=2), answer(third, page=3)]
    assert save(client, exam.forms[0], drawn).status_code == 200

    on_page_3: list[int] = [r["id"] for r in regions_of(client, exam.id) if r["page"] == 3]
    copy_id = int(scans_of(client, exam.id)["copies"][0]["id"])
    own: Response = client.put(  # the copy's own replacement of the region on page 3
        url=f"/api/copies/{copy_id}/regions",
        json={"regions": [answer(third, page=3, y=0.35, replaces_id=on_page_3[0])]},
    )
    assert own.status_code == 200, own.json()

    refused: Response = client.put(
        url=f"/api/exams/{exam.id}/pages-per-copy", json={"pages_per_copy": 2}
    )
    assert refused.status_code == 409
    assert refused.json()["code"] == "pages_per_copy_regions"
    assert refused.json()["ids"] == on_page_3  # what would be deleted
    assert save(client, exam.forms[0], regions_of(client, exam.id)[:3]).status_code == 200

    changed: Response = client.put(
        url=f"/api/exams/{exam.id}/pages-per-copy",
        json={"pages_per_copy": 2, "drop_regions": True},
    )
    assert changed.status_code == 200, changed.json()
    assert [r["page"] for r in regions_of(client, exam.id)] == [1, 2]  # replacement gone too
    assert save(client, exam.forms[0], regions_of(client, exam.id)).status_code == 200


def test_an_upload_with_fewer_pages_per_copy_asks_before_deleting_regions(
    client: TestClient, exam: Exam, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    run_jobs()
    first, second, third = exam.exercises[0]
    drawn: list[Json] = [answer(first), answer(second, page=2), answer(third, page=3)]
    assert save(client, exam.forms[0], drawn).status_code == 200
    uploads: list[int] = [upload["id"] for upload in scans_of(client, exam.id)["uploads"]]
    deleted: Response = client.post(url="/api/uploads/delete", json={"ids": uploads})
    assert deleted.status_code == 204, deleted.json()
    folder, _ = scan_sets("singles")

    def upload(**form: Any) -> Response:  # noqa: ANN401
        return upload_scans(
            client,
            exam.id,
            [folder / "Keller_Ben.pdf"],
            kind="per_student",
            form_id=None,
            pages_per_copy=2,
            **form,
        )

    refused: Response = upload()
    assert refused.status_code == 409
    assert refused.json()["code"] == "pages_per_copy_regions"
    assert scans_of(client, exam.id)["uploads"] == []  # nothing stored
    assert upload(drop_regions=True).status_code == 201
    assert [r["page"] for r in regions_of(client, exam.id)] == [1, 2]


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


def test_a_form_has_one_name_box_which_moves_when_redrawn(client: TestClient, exam: Exam) -> None:
    twice: Response = save(client, exam.forms[0], [name_box(), name_box(y=0.5)])
    assert twice.status_code == 409
    assert twice.json()["code"] == "name_box_twice"

    saved: Response = save(client, exam.forms[0], [name_box(), mask(y=0.5)])
    assert saved.status_code == 200, saved.json()
    stored: Json = next(r for r in saved.json()["regions"] if r["kind"] == "name")
    assert (stored["exercise_id"], stored["page"]) == (None, 1)
    moved: Response = save(client, exam.forms[0], [name_box(id=stored["id"], y=0.2)])
    assert [(r["id"], r["kind"], r["y"]) for r in moved.json()["regions"]] == [
        (stored["id"], "name", 0.2)
    ]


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

    students: Json = {
        "copies_without_variant": 0,
        "students_missing": 3,
        "absent": 0,
        "copies_released": 0,
        "reports_to_send": 0,
    }
    students |= {"forms_without_name_box": 1}
    assert (
        progress()
        == {
            "copies": 0,
            "uploads_not_ready": 1,
            "exercises_without_region": 3,
            "copies_without_student": 0,
        }
        | students
    )
    run_jobs()
    assert (
        progress()
        == {
            "copies": 1,
            "uploads_not_ready": 0,
            "exercises_without_region": 3,
            "copies_without_student": 1,
        }
        | students
    )
    first, second, _ = exam.exercises[0]
    # Two parts of one exercise count once; a mask counts for none.
    assert save(
        client, exam.forms[0], [answer(first, y=0.1), answer(first, y=0.55), mask()]
    ).is_success
    assert progress()["exercises_without_region"] == 2
    assert save(client, exam.forms[0], [answer(first), answer(second, page=2)]).is_success
    assert progress()["exercises_without_region"] == 1
    assert progress()["forms_without_name_box"] == 1
    assert save(client, exam.forms[0], [answer(first), name_box()]).is_success
    assert progress()["forms_without_name_box"] == 0
