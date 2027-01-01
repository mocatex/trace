"""Other websites in the same browser can't read or change anything in TRACE."""

import pytest
from fastapi.testclient import TestClient

from tests.helpers import create_class
from trace_app.config import Settings
from trace_app.main import create_app

MODULE = {"code": "m319", "name": "M"}


@pytest.fixture
def released(settings: Settings) -> Settings:
    """As people run it: no extra host names, no dev tools."""
    return settings.model_copy(update={"extra_hosts": ""})


@pytest.mark.parametrize(
    "address", ["http://localhost:8723", "http://127.0.0.1:8001", "http://[::1]:8723"]
)
def test_traces_own_page_reads_and_changes(released: Settings, address: str) -> None:
    with TestClient(create_app(released), base_url=address) as client:
        assert client.post("/api/modules", json=MODULE, headers={"Origin": address}).is_success
        assert client.get("/api/modules").json()[0]["code"] == "m319"


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example", "http://localhost:3000", "http://localhost", "null", "http://[", ""],
)
def test_another_page_cant_change_anything(released: Settings, origin: str) -> None:
    with TestClient(create_app(released), base_url="http://localhost:8723") as client:
        class_id: int = create_class(client)
        headers = {"Origin": origin}
        for refused in (
            client.post("/api/modules", json=MODULE, headers=headers),
            client.post("/api/updates/check", headers=headers),
            client.post(
                "/api/courses/1/exam-file", files={"file": ("a.trace", b"x")}, headers=headers
            ),
            client.delete(f"/api/classes/{class_id}", headers=headers),
        ):
            assert refused.status_code == 403
            assert refused.json()["code"] == "foreign_origin"
        assert client.get("/api/modules").json() == []
        assert len(client.get("/api/classes").json()) == 1


@pytest.mark.parametrize(
    "host", ["evil.example:8723", "localhost.evil.example", "localhost@evil.example", "[", ""]
)
def test_trace_answers_only_under_its_own_name(released: Settings, host: str) -> None:
    """A website whose name points at 127.0.0.1 could read everything otherwise."""
    with TestClient(create_app(released), base_url="http://localhost:8723") as client:
        for path in ("/api/classes", "/", "/api/health"):
            refused = client.get(path, headers={"Host": host})
            assert refused.status_code == 403
            assert refused.json()["code"] == "foreign_host"


def test_further_names_can_be_allowed(released: Settings) -> None:
    more: Settings = released.model_copy(update={"extra_hosts": "trace.lan, school-mac"})
    with TestClient(create_app(more), base_url="http://Trace.lan:8723") as client:
        own = {"Origin": "http://trace.lan:8723"}
        assert client.post("/api/modules", json=MODULE, headers=own).is_success


def test_the_api_docs_exist_only_in_development(released: Settings) -> None:
    """Their page loads its code from the internet."""
    with TestClient(create_app(released), base_url="http://localhost:8723") as client:
        for path in ("/api/docs", "/api/openapi.json", "/api/redoc"):
            assert client.get(path).status_code == 404
    tools: Settings = released.model_copy(update={"dev_tools": True})
    with TestClient(create_app(tools), base_url="http://localhost:8723") as client:
        assert client.get("/api/docs").status_code == 200
        assert "/api/health" in client.get("/api/openapi.json").json()["paths"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/exams/99999999999999999999",
        "/api/classes/99999999999999999999/courses",
        "/api/pages/99999999999999999999/image",
    ],
)
def test_an_impossible_number_isnt_a_server_error(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 422
    assert response.json()["code"] == "number_too_large"


def test_impossible_characters_arent_a_server_error(client: TestClient) -> None:
    response = client.post(
        "/api/modules",
        content=rb'{"code": "m1", "name": "\ud800"}',  # half of a character
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "name"]
