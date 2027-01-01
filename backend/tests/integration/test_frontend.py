from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2._models import Response

from trace_app.config import Settings
from trace_app.main import create_app


@pytest.fixture
def client(tmp_path: Path, settings: Settings) -> Iterator[TestClient]:
    """A started app that serves a tiny built frontend from a temporary folder."""
    dist: Path = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<p>TRACE</p>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside the frontend folder")
    with TestClient(create_app(settings.model_copy(update={"frontend_dir": dist}))) as started:
        yield started


def test_files_are_served(client: TestClient) -> None:
    assert client.get(url="/assets/app.js").text == "console.log(1)"


def test_app_pages_get_index_html(client: TestClient) -> None:
    for path in ["/", "/classes", "/classes/3"]:
        assert client.get(url=path).text == "<p>TRACE</p>"


def test_after_an_update_the_browser_gets_the_new_page(client: TestClient) -> None:
    """index.html is asked for every time; the assets it names never change."""
    assert client.get(url="/classes").headers["cache-control"] == "no-cache"
    assert "immutable" in client.get(url="/assets/app.js").headers["cache-control"]


@pytest.mark.parametrize("path", ["/assets/app-old.js", "/assets/", "/%00", "/assets/%00"])
def test_what_cant_be_a_page_is_not_found(client: TestClient, path: str) -> None:
    response: Response = client.get(url=path)
    assert response.status_code == 404
    assert "TRACE" not in response.text


def test_unknown_api_paths_stay_404(client: TestClient) -> None:
    response: Response = client.get(url="/api/nope")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_api_still_works(client: TestClient) -> None:
    assert client.get(url="/api/health").json()["status"] == "ok"


def test_files_outside_the_frontend_folder_are_not_served(client: TestClient) -> None:
    for path in ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"]:
        assert "outside" not in client.get(url=path).text
