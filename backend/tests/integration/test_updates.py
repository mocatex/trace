"""/api/updates, with a file in place of GitHub's list of releases."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from trace_app.config import Settings
from trace_app.db.models.job import Job
from trace_app.domain.jobs import JobStatus
from trace_app.main import create_app
from trace_app.services import updates
from trace_app.storage.data_dir import DataDir

type Json = Any

URL: str = "/api/updates"


class GitHub:
    def __init__(self, file: Path) -> None:
        self.file: Path = file
        self.url: str = file.as_uri()

    def releases(self, *releases: dict[str, object]) -> None:
        self.file.write_text(json.dumps(releases))


def release(version: str, notes: str = "- New", **more: object) -> dict[str, object]:
    return {"tag_name": f"v{version}", "body": notes, "draft": False, "prerelease": False, **more}


@pytest.fixture
def github(tmp_path: Path) -> GitHub:
    return GitHub(tmp_path / "releases.json")


@pytest.fixture
def settings(settings: Settings, github: GitHub, tmp_path: Path) -> Settings:
    changelog: Path = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n## 9.0.0\n- Later\n\n## 0.2.0\n- **Two**\n\n## 0.1.0\n- One\n"
    )
    return settings.model_copy(update={"updates_url": github.url, "changelog": changelog})


@pytest.fixture(autouse=True)
def version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updates, "__version__", "0.2.0")


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Without the daily check, which would ask at the same time as the tests."""
    monkeypatch.setattr(updates.UpdateChecker, "start", lambda _self: None)
    with TestClient(create_app(settings)) as client:
        yield client


def check(client: TestClient) -> Json:
    response = client.post(f"{URL}/check")
    assert response.status_code == 200, response.text
    return response.json()


def versions(notes: Json) -> list[str]:
    return [str(entry["version"]) for entry in notes]


def test_all_newer_versions_are_shown_with_what_is_new(client: TestClient, github: GitHub) -> None:
    before: Json = client.get(URL).json()
    assert (before["checked_at"], before["newer"]) == (None, [])
    assert versions(before["news"]) == ["0.2.0"]
    assert before["news"][0]["html"] == "<ul>\n<li><strong>Two</strong></li>\n</ul>\n"

    github.releases(
        release("0.3.0", "- <script>x</script>"),
        release("0.10.0"),
        release("0.2.0"),
        release("0.11.0-rc.1", prerelease=True),
        release("0.12.0", draft=True),
        {"tag_name": "something-else"},
    )
    found: Json = check(client)
    assert versions(found["newer"]) == ["0.10.0", "0.3.0"]
    assert "<script>" not in found["newer"][1]["html"]
    assert not found["check_failed"]


def test_a_test_version_is_offered_the_next_one(
    client: TestClient, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(updates, "__version__", "0.2.0-rc.1")
    github.releases(release("0.2.0-rc.2", prerelease=True), release("0.2.0-rc.1", prerelease=True))
    found: Json = check(client)
    assert versions(found["newer"]) == ["0.2.0-rc.2"]
    assert versions(found["news"]) == ["0.2.0"]


def test_the_news_are_everything_since_the_version_before(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def news_of(version: str) -> list[str]:
        monkeypatch.setattr(updates, "__version__", version)
        with TestClient(create_app(settings)) as client:
            return versions(client.get(URL).json()["news"])

    assert news_of("0.1.0") == ["0.1.0"]
    assert news_of("9.0.0") == ["9.0.0", "0.2.0"]  # two versions at once
    assert news_of("9.0.0") == ["9.0.0", "0.2.0"]  # still, after another start
    assert news_of("0.2.0") == ["0.2.0"]  # back to an older one


def test_without_internet_the_last_answer_stays(client: TestClient, github: GitHub) -> None:
    github.releases(release("0.3.0"))
    check(client)
    for broken in ("{not json", None):
        if broken is None:
            github.file.unlink()
        else:
            github.file.write_text(broken)
        found: Json = check(client)
        assert found["check_failed"]
        assert versions(found["newer"]) == ["0.3.0"]


def test_it_asks_once_a_day_unless_switched_off(
    client: TestClient, github: GitHub, sessions: sessionmaker[Session]
) -> None:
    checker = updates.UpdateChecker(sessions, github.url)
    now: datetime = datetime.now(tz=UTC)

    def newer_after(hours: float) -> list[str]:
        checker.check_if_due(github.url, now + timedelta(hours=hours))
        return versions(client.get(URL).json()["newer"])

    github.releases(release("0.3.0"))
    assert newer_after(hours=0) == ["0.3.0"]
    github.releases(release("0.4.0"))
    assert newer_after(hours=23) == ["0.3.0"]
    assert client.put(URL, json={"enabled": False}).json()["enabled"] is False
    assert newer_after(hours=25) == ["0.3.0"]
    assert client.put(URL, json={"enabled": True}).json()["enabled"] is True
    assert newer_after(hours=25) == ["0.4.0"]


def test_updating_waits_for_running_work_and_names_the_version(
    client: TestClient,
    github: GitHub,
    session: Session,
    data_dir: DataDir,
    settings: Settings,
) -> None:
    assert client.post(f"{URL}/request").json()["code"] == "no_update"
    github.releases(release("0.3.0"), release("0.4.0"))
    check(client)

    job = Job(type="demo", status=JobStatus.RUNNING)
    session.add(job)
    session.commit()
    assert client.post(f"{URL}/request").json()["code"] == "trace_busy"
    assert not data_dir.wanted_version.exists()

    job.status = JobStatus.PAUSED  # goes on after the restart
    session.commit()
    session.close()
    assert client.post(f"{URL}/request").status_code == 204
    assert data_dir.wanted_version.read_text() == "0.4.0\n"


def test_a_start_forgets_the_request(settings: Settings, data_dir: DataDir) -> None:
    data_dir.internal.mkdir(parents=True)
    data_dir.wanted_version.write_text("0.3.0\n")
    with TestClient(create_app(settings.model_copy(update={"updates_url": None}))) as client:
        assert not data_dir.wanted_version.exists()
        assert client.get(URL).json()["can_check"] is False
        assert client.post(f"{URL}/check").json()["code"] == "updates_off"


def test_the_computer_says_if_it_can_update(client: TestClient, data_dir: DataDir) -> None:
    marker: dict[str, object] = {"system": "mac", "path": "/x", "key": "12"}
    data_dir.launcher.write_text(json.dumps(marker))  # written by an older setup-link
    assert client.get(URL).json()["can_update"] is False
    data_dir.launcher.write_text(json.dumps(marker | {"can_update": True}))
    assert client.get(URL).json()["can_update"] is True
