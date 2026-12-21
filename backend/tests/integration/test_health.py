from fastapi.testclient import TestClient
from httpx2 import Response

from trace_app import __version__
from trace_app.config import Settings
from trace_app.main import create_app


def test_health_reports_version_and_backend() -> None:
    client = TestClient(create_app(Settings(grader_backend="fake")))

    response: Response = client.get(url="/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "grader_backend": "fake",
        "claude_cli": None,  # natively, TRACE never looks at the laptop's Claude Code
    }
