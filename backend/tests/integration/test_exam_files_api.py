"""The TRACE exam file (M8 step 6): export an exam, import it as a new exam in a course."""

import hashlib
import io
import json
import zipfile
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.helpers import picture
from tests.integration import test_exam_copy_api as copy_tests

type Json = dict[str, Any]

# The copy tests' courses and source exam, shared as fixtures.
module_id = copy_tests.module_id
last_year = copy_tests.last_year
this_year = copy_tests.this_year
source = copy_tests.source
exercise_of = copy_tests.exercise


def export(client: TestClient, exam_id: int) -> Response:
    return client.get(url=f"/api/exams/{exam_id}/file")


def import_file(client: TestClient, course_id: int, data: bytes) -> Response:
    return client.post(
        url=f"/api/courses/{course_id}/exam-file",
        files={"file": ("exam.trace.zip", data, "application/zip")},
    )


def contents(data: bytes) -> tuple[Json, list[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return json.loads(archive.read("exam.json")), archive.namelist()


def zipped(exam_json: object, files: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w") as archive:
        archive.writestr("exam.json", json.dumps(exam_json))
        for name, data in (files or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def minimal(**exam: object) -> Json:
    """A file with one class exam and one exercise."""
    return {
        "format": "trace-exam",
        "version": 1,
        "exam": {
            "title": "Probe",
            "exam_date": "2027-01-20",
            "language": "de",
            "mode": "class",
            "forms": [
                {
                    "exercises": [
                        {"label": "1", "task": "Tu es.", "max_points": 2, "point_step": 0.5}
                    ]
                }
            ],
        }
        | exam,
    }


def test_an_exam_is_exported_and_imported_as_a_new_exam(
    client: TestClient, source: Json, this_year: int
) -> None:
    exported: Response = export(client, source["id"])

    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/zip"
    assert "M319-INF22A-01.trace.zip" in exported.headers["content-disposition"]
    content, names = contents(exported.content)
    assert (content["format"], content["version"]) == ("trace-exam", 1)
    assert content["exam"]["exam_code"] == "M319-INF22A-01"
    [figure_file] = [name for name in names if name.startswith("figures/")]
    assert sorted(names) == ["exam.json", figure_file]  # nothing else: no student data

    response: Response = import_file(client, this_year, exported.content)

    assert response.status_code == 201, response.json()
    exam: Json = response.json()
    assert (exam["course"]["id"], exam["status"], exam["exam_code"]) == (
        this_year,
        "setup",
        "M319-INF23A-01",  # suggested for the course
    )
    assert (exam["title"], exam["exam_date"], exam["language"]) == (
        "Schlussprüfung",
        source["exam_date"],
        "en",
    )
    assert exam["settings"] == source["settings"]
    assert exam["grade_scale"] == source["grade_scale"]
    assert exam["copied_from"] is None
    [form] = exam["forms"]
    assert [(e["label"], e["title"]) for e in form["exercises"]] == [("1", "ERD"), ("2", None)]
    first: Json = exercise_of(client, form["exercises"][0]["id"])
    original: Json = exercise_of(client, source["forms"][0]["exercises"][0]["id"])
    assert (first["task"], first["max_points"]) == ("![](figure:erd)", 4)
    [version] = first["rubric_versions"]
    assert version["confirmed_at"] is None  # a draft, to be confirmed again
    assert version["rubric"] == original["rubric_versions"][-1]["rubric"]
    [figure] = first["figures"]
    assert (figure["name"], figure["file_name"]) == ("erd", original["figures"][0]["file_name"])
    assert client.get(url=figure["url"]).status_code == 200


def test_a_variant_exam_keeps_its_variants(client: TestClient, this_year: int) -> None:
    file: Json = minimal(
        mode="variants",
        forms=[
            {"label": "A", "exercises": [{"label": "1", "max_points": 2, "point_step": 1}]},
            {"label": "B", "exercises": [{"label": "1", "max_points": 2, "point_step": 1}]},
        ],
    )
    exam: Json = import_file(client, this_year, zipped(file)).json()
    assert [(f["label"], f["marker_code"]) for f in exam["forms"]] == [
        ("A", "M319-INF23A-01-A"),
        ("B", "M319-INF23A-01-B"),
    ]


def test_unknown_fields_are_ignored_and_missing_settings_get_defaults(
    client: TestClient, this_year: int
) -> None:
    file: Json = minimal() | {"made_by": "digital-exam tool"}
    response: Response = import_file(client, this_year, zipped(file))
    assert response.status_code == 201, response.json()
    [form] = response.json()["forms"]
    [only] = form["exercises"]
    assert exercise_of(client, only["id"])["rubric_versions"][0]["confirmed_at"] is None


def test_settings_this_trace_no_longer_has_are_dropped(client: TestClient, this_year: int) -> None:
    # Files exported before double grading was dropped (29.12.2026) still hold its settings.
    old: Json = {"cohort_pass": False, "double_grading": True, "double_grading_threshold": 1}
    response: Response = import_file(client, this_year, zipped(minimal(settings=old)))
    assert response.status_code == 201, response.json()
    settings: Json = response.json()["settings"]
    assert settings["cohort_pass"] is False
    assert "double_grading" not in settings


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"not a zip", "exam_file_invalid"),
        (zipped({"format": "something-else", "version": 1}), "exam_file_invalid"),
        (zipped(minimal() | {"version": 2}), "exam_file_newer"),
        (zipped(minimal(mode="variants")), "exam_file_invalid"),  # a variant without a letter
        (
            zipped(
                minimal(forms=[{"exercises": [{"label": "1", "max_points": 2.5, "point_step": 1}]}])
            ),
            "exam_file_invalid",
        ),
    ],
)
def test_files_that_cant_be_used_are_refused(
    client: TestClient, this_year: int, data: bytes, code: str
) -> None:
    response: Response = import_file(client, this_year, data)
    assert (response.status_code, response.json()["code"]) == (409, code)


def test_figures_must_be_there_and_match_their_name(client: TestClient, this_year: int) -> None:
    good: bytes = picture()
    name: str = f"{hashlib.sha256(good).hexdigest()}.png"
    file: Json = minimal(
        forms=[
            {
                "exercises": [
                    {
                        "label": "1",
                        "task": "![](figure:bild)",
                        "max_points": 2,
                        "point_step": 1,
                        "figures": [{"name": "bild", "file": name}],
                    }
                ]
            }
        ]
    )
    missing: Response = import_file(client, this_year, zipped(file))
    damaged: Response = import_file(client, this_year, zipped(file, {f"figures/{name}": b"x"}))
    fine: Response = import_file(client, this_year, zipped(file, {f"figures/{name}": good}))

    assert missing.json()["code"] == damaged.json()["code"] == "exam_file_invalid"
    assert "missing" in missing.json()["detail"]
    assert "damaged" in damaged.json()["detail"]
    assert fine.status_code == 201
