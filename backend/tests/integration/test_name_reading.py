"""The name reader in the Students step: it reads each copy's name box in the background, fills
in the students it's sure of and suggests the others. A fake reader stands in for the model."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import ScanSets
from tests.helpers import exam_with_scans_started, name_box, upload_scans, write_lock_free
from trace_app.config import Settings
from trace_app.dev_classes import INF23A, INF23A_LEFT
from trace_app.dev_scans import Student, class_list
from trace_app.ingestion.name_reader import ReaderUnavailableError
from trace_app.jobs import read_names, render_scans
from trace_app.jobs.handler import JobContext
from trace_app.jobs.worker import JobWorker
from trace_app.services import matching
from trace_app.storage.data_dir import DataDir

type Json = Any

CLASS: list[tuple[str, str]] = [
    ("Keller", "Ben"),
    ("Müller", "Anna"),
    ("Ärni", "Zoë"),
    ("Huber", "Noah"),
]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        grader_backend="fake", data_dir=tmp_path / "data", run_jobs=False, name_reader=True
    )


class FakeReader:
    """Reads the next of its answers each time (copies are read in the strip's order)."""

    def __init__(self) -> None:
        self.answers: list[list[str] | Exception] = []
        self.pictures: list[Image.Image] = []
        self.database: Path | None = None
        """Set: every reading checks that no transaction holds the write lock meanwhile."""
        self.lock_free: list[bool] = []

    def read(self, picture: Image.Image) -> list[str]:
        self.pictures.append(picture)
        if self.database is not None:
            self.lock_free.append(write_lock_free(self.database))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def reader() -> FakeReader:
    return FakeReader()


class Exam:
    """An exam of 4 students with 3 copies (one PDF per student) and no name box yet."""

    def __init__(self, client: TestClient, run: Callable[[], None], folder: Path) -> None:
        self.client: TestClient = client
        self.run: Callable[[], None] = run
        self.id: int = exam_with_scans_started(client, names=CLASS)
        pdfs = sorted(folder.glob("*.pdf"))
        assert upload_scans(client, self.id, pdfs, kind="per_student").status_code == 201
        run()
        self.form: int = client.get(url=f"/api/exams/{self.id}").json()["forms"][0]["id"]
        found: Json = self.matching()
        self.copies: list[int] = [c["id"] for c in found["copies"]]
        self.students: dict[str, int] = {s["last_name"]: s["id"] for s in found["students"]}

    def matching(self) -> Json:
        response = self.client.get(url=f"/api/exams/{self.id}/matching")
        assert response.status_code == 200, response.json()
        return response.json()

    def draw_name_box(self, **fields: Any) -> None:  # noqa: ANN401
        saved = self.client.put(
            url=f"/api/forms/{self.form}/regions", json={"regions": [name_box(**fields)]}
        )
        assert saved.status_code == 200, saved.json()

    def copy(self, index: int) -> Json:
        return self.matching()["copies"][index]

    def match(self, index: int, student: str | None) -> None:
        response = self.client.put(
            url=f"/api/exams/{self.id}/matches",
            json={
                "matches": [
                    {
                        "copy_id": self.copies[index],
                        "student_id": None if student is None else self.students[student],
                    }
                ]
            },
        )
        assert response.status_code == 200, response.json()


@pytest.fixture
def run(
    sessions: sessionmaker[Session], data_dir: DataDir, reader: FakeReader
) -> Callable[[], None]:
    """Runs the waiting jobs (rendering, splitting, reading names with the fake reader)."""
    worker = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=data_dir, read_names=True),
        handlers={
            render_scans.TYPE: render_scans.RenderScans(),
            read_names.TYPE: read_names.ReadNames(reader=lambda _: reader),
        },
    )

    def run_all() -> None:
        while worker.run_next():
            pass

    return run_all


@pytest.fixture
def exam(client: TestClient, scan_sets: ScanSets, run: Callable[[], None]) -> Exam:
    folder, _ = scan_sets("singles")
    return Exam(client, run, folder)


def misread(name: str) -> str:
    """The name as a reader might get it wrong: two letters of its last word swapped."""
    *rest, last = name.split(" ")
    at: int = max(len(last) - 3, 0)
    return " ".join([*rest, last[:at] + last[at + 1] + last[at] + last[at + 2 :]])


def test_the_messy_stacks_names_find_their_students(
    client: TestClient, scan_sets: ScanSets, run: Callable[[], None], reader: FakeReader
) -> None:
    """The names as the messy stack's students wrote them (umlauts spelled out, last name
    first, an initial, a typo), each read with two more letters swapped, one student absent:
    every copy gets its student, filled in or suggested, and never a wrong one."""
    folder, manifest = scan_sets("messy")
    students: list[Student] = class_list(INF23A, INF23A_LEFT)
    exam_id: int = exam_with_scans_started(
        client, names=[(s.last_name, s.first_name) for s in students]
    )
    assert upload_scans(client, exam_id, [folder / "messy.pdf"]).status_code == 201
    run()
    (stack,) = manifest.uploads
    reader.answers = [[misread(copy.name_written)] for copy in stack.copies]
    form: Json = client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["id"]
    drawn = client.put(url=f"/api/forms/{form}/regions", json={"regions": [name_box()]})
    assert drawn.status_code == 200, drawn.json()
    run()
    assert reader.answers == []  # every copy was read, once

    found: Json = client.get(url=f"/api/exams/{exam_id}/matching").json()
    ids: dict[tuple[str, str], int] = {
        (s["last_name"], s["first_name"]): s["id"] for s in found["students"]
    }
    whose: list[int] = [ids[c.student.last_name, c.student.first_name] for c in stack.copies]
    filled: list[int | None] = [c["student_id"] for c in found["copies"]]
    suggested: list[int | None] = [
        c["suggestion"]["student_id"] if c["suggestion"] else None for c in found["copies"]
    ]
    assert len(filled) == len(whose) == 10
    for truth, student, suggestion in zip(whose, filled, suggested, strict=True):
        assert truth in (student, suggestion)
        assert student in (truth, None)  # nothing wrong filled in
    assert sum(student is not None for student in filled) >= 8  # most of them sure
    (absent,) = manifest.absent
    assert ids[absent.last_name, absent.first_name] not in [*filled, *suggested]


def test_drawing_the_name_box_starts_reading(exam: Exam, reader: FakeReader) -> None:
    assert exam.matching()["reader"] == {"state": "idle", "done": 0, "total": 0, "error": None}
    exam.draw_name_box()
    assert exam.matching()["reader"]["state"] == "waiting"
    reader.answers = [["Keller Ben"], ["Anna Muller ."], ["xq"]]
    exam.run()
    assert len(reader.pictures) == 3
    assert exam.matching()["reader"]["state"] == "idle"


def test_an_absent_student_is_filled_in_only_if_they_write_the_exam_later(
    exam: Exam, client: TestClient, reader: FakeReader
) -> None:
    huber: int = exam.students["Huber"]
    url: str = f"/api/exams/{exam.id}"
    assert client.put(url=f"{url}/absences/{huber}", json={"absent": True}).status_code == 204
    reader.answers = [["Keller Ben"], ["Anna Muller"], ["Huber Noah"]]
    exam.draw_name_box()
    exam.run()
    assert exam.copy(2)["student_id"] is None
    assert exam.copy(2)["suggestion"]["student_id"] != huber  # the only other one left

    planned = {"student_ids": [huber], "form_id": exam.form}
    assert client.put(url=f"{url}/late-students", json=planned).status_code == 204
    assert exam.copy(2)["suggestion"]["student_id"] == huber


def test_sure_ones_are_filled_in_and_unsure_ones_only_suggested(
    exam: Exam, reader: FakeReader
) -> None:
    reader.answers = [["Keller Ben ____"], ["Mul Huber"], ["xq"]]
    exam.draw_name_box()
    exam.run()
    first, second, third = exam.matching()["copies"]
    assert first["student_id"] == exam.students["Keller"]
    assert first["by_reader"]
    assert first["read_as"] == "Keller Ben"
    assert first["suggestion"] is None  # it has its student
    # "Mul Huber" fits Noah Huber best, but Anna Müller nearly as well: only suggested.
    assert second["student_id"] is None
    assert not second["by_reader"]
    assert second["read_as"] == "Mul Huber"
    assert second["suggestion"] == {"student_id": exam.students["Huber"], "sure": False}
    assert third["student_id"] is None
    assert third["suggestion"] is None
    assert (
        exam.client.get(url=f"/api/exams/{exam.id}").json()["progress"]["copies_without_student"]
        == 2
    )


def test_the_teachers_choice_is_never_overwritten(exam: Exam, reader: FakeReader) -> None:
    exam.match(0, "Huber")  # before the reader: copy 1 is Noah Huber
    reader.answers = [["Keller Ben"], ["Anna Müller 1 ."], ["Zoë Ärni"]]
    exam.draw_name_box()
    exam.run()
    first, second, third = exam.matching()["copies"]
    assert second["read_as"] == "Anna Müller"  # a stray number cut off
    assert first["student_id"] == exam.students["Huber"]
    assert not first["by_reader"]
    assert second["student_id"] == exam.students["Müller"]
    assert third["student_id"] == exam.students["Ärni"]
    # The teacher changes a filled-in one: it's theirs now.
    exam.match(1, "Keller")
    assert not exam.copy(1)["by_reader"]


def test_a_student_taken_away_stays_away_until_the_picture_changes(
    exam: Exam, reader: FakeReader
) -> None:
    reader.answers = [["Keller Ben"], ["Anna Müller"], ["xq"]]
    exam.draw_name_box()
    exam.run()
    exam.match(0, None)
    exam.client.post(url=f"/api/exams/{exam.id}/name-reader", json={})
    exam.run()
    assert exam.copy(0)["student_id"] is None
    assert exam.copy(0)["suggestion"]["student_id"] == exam.students["Keller"]
    # A moved name box is a new picture: read again, and filled in again.
    reader.answers = [["Keller Ben"], ["Anna Müller"], ["xq"]]
    exam.draw_name_box(y=0.13)
    exam.run()
    assert len(reader.pictures) == 6
    assert exam.copy(0)["student_id"] == exam.students["Keller"]
    assert exam.copy(1)["student_id"] == exam.students["Müller"]  # kept, not filled twice


def test_reading_lets_others_write_meanwhile(
    exam: Exam, reader: FakeReader, data_dir: DataDir
) -> None:
    """Reading (the first time with the model's download) takes a while: no transaction may
    hold the database meanwhile, or every request waits, and fails after half a minute."""
    reader.database = data_dir.database
    reader.answers = [["Keller Ben"], ["Anna Müller"], ["xq"]]
    exam.draw_name_box()
    exam.run()
    assert reader.lock_free == [True, True, True]


def test_showing_a_name_box_lets_others_write_meanwhile(
    exam: Exam, data_dir: DataDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_free: list[bool] = []
    cut_name_box: Callable[..., Image.Image | None] = matching.cut_name_box

    def checked(*args: Any, **kwargs: Any) -> Image.Image | None:  # noqa: ANN401 -- passed on
        lock_free.append(write_lock_free(data_dir.database))
        return cut_name_box(*args, **kwargs)

    monkeypatch.setattr(matching, "cut_name_box", checked)
    exam.draw_name_box()
    response = exam.client.get(url=f"/api/copies/{exam.copies[0]}/name-box")
    assert response.status_code == 200
    assert lock_free == [True]


def test_names_already_read_are_not_read_again(exam: Exam, reader: FakeReader) -> None:
    reader.answers = [["Keller Ben"], ["Anna Müller"], ["xq"]]
    exam.draw_name_box()
    exam.run()
    response = exam.client.post(url=f"/api/exams/{exam.id}/name-reader", json={})
    assert response.json()["state"] == "idle"
    exam.run()
    assert len(reader.pictures) == 3


def test_a_picture_that_cant_be_read_is_left_for_the_teacher(
    exam: Exam, reader: FakeReader
) -> None:
    reader.answers = [RuntimeError("odd picture"), ["Anna Müller"], ["Zoë Ärni"]]
    exam.draw_name_box()
    exam.run()
    first, second, _ = exam.matching()["copies"]
    assert first["student_id"] is None
    assert first["read_as"] == ""
    assert second["student_id"] == exam.students["Müller"]
    assert exam.matching()["reader"]["state"] == "idle"


def test_without_internet_it_fails_and_tries_again_only_when_asked(
    exam: Exam, reader: FakeReader
) -> None:
    reader.answers = [ReaderUnavailableError("Couldn't download the name reader: offline")]
    exam.draw_name_box()
    exam.run()
    state: Json = exam.matching()["reader"]
    assert state["state"] == "failed"
    assert "offline" in state["error"]
    assert {c["student_id"] for c in exam.matching()["copies"]} == {None}
    # Opening the Students step again doesn't retry by itself; the Retry button does.
    assert (
        exam.client.post(url=f"/api/exams/{exam.id}/name-reader", json={}).json()["state"]
        == "failed"
    )
    reader.answers = [["Keller Ben"], ["Anna Müller"], ["xq"]]
    retried: Json = exam.client.post(
        url=f"/api/exams/{exam.id}/name-reader", json={"retry": True}
    ).json()
    assert retried["state"] == "waiting"
    exam.run()
    assert exam.copy(0)["student_id"] == exam.students["Keller"]


def test_new_copies_are_read_once_they_are_split(
    exam: Exam, reader: FakeReader, scan_sets: ScanSets
) -> None:
    reader.answers = [["xq"], ["xq"], ["xq"]]
    exam.draw_name_box()
    exam.run()
    folder, _ = scan_sets("singles")
    reader.answers = [["Huber Noah"]]
    pdf = sorted(folder.glob("*.pdf"))[0]
    assert upload_scans(exam.client, exam.id, [pdf], kind="per_student").status_code == 201
    exam.run()  # renders, splits, then reads the new copy
    assert len(reader.pictures) == 4
    assert exam.matching()["copies"][3]["student_id"] == exam.students["Huber"]


def test_the_reader_turned_off_reads_nothing(
    client: TestClient, settings: Settings, exam: Exam, reader: FakeReader
) -> None:
    settings.name_reader = False
    exam.draw_name_box()
    assert exam.matching()["reader"]["state"] == "off"
    assert (
        exam.client.post(url=f"/api/exams/{exam.id}/name-reader", json={}).json()["state"] == "off"
    )
    exam.run()
    assert reader.pictures == []


def test_the_reader_only_gets_the_name_box(exam: Exam, reader: FakeReader) -> None:
    reader.answers = [["xq"], ["xq"], ["xq"]]
    exam.draw_name_box(width=0.4, height=0.05)
    exam.run()
    picture: Image.Image = reader.pictures[0]
    # A name box 40 % by 5 % of an A4 page (84 by 15 mm) with 2 mm around it, give or take
    # a scanner's size: nothing else of the page.
    assert picture.width == pytest.approx(88 * 200 / 25.4, abs=10)
    assert picture.height == pytest.approx(19 * 200 / 25.4, abs=10)
