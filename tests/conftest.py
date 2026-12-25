from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


@pytest.fixture()
def captures(tmp_path):
    path = tmp_path / "captures"
    path.mkdir()
    return path


@pytest.fixture()
def client(captures):
    with TestClient(create_app(captures)) as client:
        client.app.state.camera.min_free_bytes = 0
        client.post("/api/settings", json={"settings": {"ExposureTime": 1000}})
        yield client


@pytest.fixture()
def finish(client):
    """Wait for the running capture and return its final status."""

    def wait() -> dict:
        wait_until(lambda: client.get("/api/status").json()["state"] == "idle")
        return client.get("/api/status").json()["job"]

    return wait
