"""/api/mark-scale: the mark table and the points → mark lookup."""

from typing import Any

from fastapi.testclient import TestClient


def test_gives_the_points_needed_per_half_mark(client: TestClient) -> None:
    response = client.get(
        url="/api/mark-scale", params={"points_for_top_mark": 48, "point_step": 0.5}
    )
    assert response.status_code == 200
    body: Any = response.json()
    assert body["mark"] is None
    needed: dict[float, float] = {row["mark"]: row["points"] for row in body["points_needed"]}
    assert list(needed) == [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0]
    assert needed[4.0] == 29
    assert needed[6.0] == 48


def test_looks_up_the_mark_for_some_points(client: TestClient) -> None:
    body: Any = client.get(
        url="/api/mark-scale",
        params={"points_for_top_mark": 48, "point_step": 0.5, "points": 24},
    ).json()
    assert body["mark"] == 3.5


def test_refuses_impossible_scales(client: TestClient) -> None:
    for params in (
        {"points_for_top_mark": 0, "point_step": 0.5},
        {"points_for_top_mark": 48, "point_step": 0},
        {"points_for_top_mark": 5000, "point_step": 0.5},
        {"points_for_top_mark": 48, "point_step": 0.123},
    ):
        assert client.get(url="/api/mark-scale", params=params).status_code == 422, params
