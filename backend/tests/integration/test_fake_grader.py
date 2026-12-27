"""The fake grader's options (its part of Settings > AI provider): stored, read by the grader at
every answer, and only while TRACE runs with the fake grader."""

from datetime import datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from trace_app.config import Settings
from trace_app.db.base import utc_now
from trace_app.llm.fake import FakeSettings
from trace_app.main import create_app
from trace_app.services.fake_grader import get_fake_grader

URL = "/api/settings/ai/fake"


def read_fake_grader(sessions: sessionmaker[Session]) -> FakeSettings:
    with sessions() as session:
        return get_fake_grader(session)


def test_it_starts_with_its_defaults_and_keeps_changes(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    assert client.get(url="/api/settings/ai").json()["fake"] == {
        "delay_seconds": 1.0,
        "flag_percent": 10,
        "invalid_percent": 5,
        "usage_limit_until": None,
    }
    changed: Any = client.put(
        url=URL, json={"delay_seconds": 2.5, "flag_percent": 0, "invalid_percent": 100}
    ).json()["fake"]
    assert changed["delay_seconds"] == 2.5
    assert read_fake_grader(sessions) == FakeSettings(
        delay_seconds=2.5, flag_percent=0, invalid_percent=100
    )
    assert client.get(url="/api/settings/ai").json()["fake"] == changed


def test_the_usage_limit_lasts_a_minute_and_survives_other_changes(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    before: datetime = utc_now()
    hit: Any = client.post(url=f"{URL}/usage-limit").json()["fake"]
    until: datetime = datetime.fromisoformat(hit["usage_limit_until"])
    assert before + timedelta(minutes=1) <= until <= utc_now() + timedelta(minutes=1)
    assert read_fake_grader(sessions).usage_limit_until == until

    client.put(url=URL, json={"delay_seconds": 0, "flag_percent": 10, "invalid_percent": 5})
    assert read_fake_grader(sessions).usage_limit_until == until


def test_values_out_of_range_are_refused(client: TestClient) -> None:
    for wrong in ({"delay_seconds": 31}, {"flag_percent": 101}, {"invalid_percent": -1}):
        body: dict[str, float] = {
            "delay_seconds": 1,
            "flag_percent": 10,
            "invalid_percent": 5,
        } | wrong
        assert client.put(url=URL, json=body).status_code == 422


def test_only_while_trace_runs_with_the_fake_grader(settings: Settings) -> None:
    with TestClient(create_app(settings.model_copy(update={"grader_backend": "cli"}))) as client:
        found = client.get(url="/api/settings/ai").json()
        response = client.post(url=f"{URL}/usage-limit")
    assert (found["provider"], found["fake"]) == ("claude_code", None)
    assert (response.status_code, response.json()["code"]) == (409, "fake_grader_off")
