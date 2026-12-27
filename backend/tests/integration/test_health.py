from pathlib import Path

from fastapi.testclient import TestClient
from httpx2 import Response

from trace_app import __version__
from trace_app.config import DEV_DATA_DIR, Settings
from trace_app.main import create_app


def test_health_reports_version_and_backend(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:  # started: the AI part reads the database
        response: Response = client.get(url="/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "grader_backend": "fake",
        "ai": {"provider": "fake", "version": None, "credentials": "not_needed", "issue": None},
        "dev_tools": False,  # off unless the data folder is data-dev/
    }


def test_dev_tools_follow_the_data_folder(tmp_path: Path) -> None:
    assert Settings(data_dir=DEV_DATA_DIR).dev_tools_on
    assert not Settings(data_dir=tmp_path).dev_tools_on
    assert Settings(data_dir=tmp_path, dev_tools=True).dev_tools_on


def test_dev_routes_exist_only_with_dev_tools(settings: Settings) -> None:
    without = TestClient(create_app(settings))
    with_tools = TestClient(create_app(settings.model_copy(update={"dev_tools": True})))

    assert "/api/dev/demo-job" not in without.get(url="/api/openapi.json").json()["paths"]
    assert "/api/dev/demo-job" in with_tools.get(url="/api/openapi.json").json()["paths"]
