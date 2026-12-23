"""/api/markdown: the editor's live preview and the code colors."""

from fastapi.testclient import TestClient
from httpx2 import Response


def test_markdown_comes_back_as_html(client: TestClient) -> None:
    response: Response = client.post(url="/api/markdown", json={"text": "**fett** $a+b$"})
    assert response.json() == {
        "html": '<p><strong>fett</strong> <span class="math inline">a+b</span></p>\n'
    }


def test_very_long_texts_are_refused(client: TestClient) -> None:
    response: Response = client.post(url="/api/markdown", json={"text": "x" * 20_001})
    assert response.status_code == 422


def test_the_code_colors_are_a_stylesheet(client: TestClient) -> None:
    response: Response = client.get(url="/api/markdown/code-styles.css")
    assert response.headers["content-type"].startswith("text/css")
    assert ".markdown pre .tok-k {" in response.text
    assert ".dark .markdown pre .tok-k {" in response.text
