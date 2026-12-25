"""The HTTP API on top of the demo camera."""

from __future__ import annotations

import asyncio
import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.camera.stream import FrameHub
from app.main import create_app
from tests.conftest import wait_until


def visible(folder):
    return sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))


def test_index_is_served(client):
    response = client.get("/")
    assert "HQAstroCam" in response.text
    assert response.headers["cache-control"] == "no-cache"


def test_settings_survive_a_restart(captures):
    with TestClient(create_app(captures)) as client:
        client.post("/api/settings", json={"settings": {"ExposureTime": 1234}})
        client.post("/api/presets", json={"label": "My Orion"})
    with TestClient(create_app(captures)) as client:
        data = client.get("/api/settings").json()
        assert data["settings"]["ExposureTime"] == 1234
        assert data["presets"]["user_my_orion"]["custom"]


def test_damaged_state_file_is_ignored(captures):
    (captures / ".astrocam-state.json").write_text('{"settings": [')
    with TestClient(create_app(captures)) as client:
        assert client.get("/api/settings").status_code == 200


def test_presets(client):
    settings = client.post("/api/preset", json={"preset": "deep_sky"}).json()["settings"]
    assert settings["ExposureTime"] == 30_000_000
    assert client.post("/api/preset", json={"preset": "nope"}).status_code == 404
    assert client.post("/api/presets", json={"label": "!!"}).status_code == 422
    assert client.delete("/api/presets/deep_sky").status_code == 404
    key = client.post("/api/presets", json={"label": "M42"}).json()["key"]
    assert key not in client.delete(f"/api/presets/{key}").json()["presets"]


def test_photo(client, finish, captures):
    assert client.post("/api/capture", json={}).status_code == 202
    job = finish()
    assert job["error"] is None and job["done"] == 1
    assert visible(captures) == [job["last_file"]]


def test_sequence_names_frames(client, finish, captures):
    client.post("/api/capture", json={"type": "dark", "count": 3, "raw": True})
    assert finish()["done"] == 3
    names = visible(captures)
    assert len(names) == 6
    assert names[0].startswith("dark_") and "_1ms_g4.0_0001" in names[0]


def test_two_photos_in_one_second_do_not_overwrite(client, finish, captures):
    for _ in range(3):
        client.post("/api/capture", json={})
        finish()
    assert len(visible(captures)) == 3


def test_cancel_sequence(client, finish):
    client.post("/api/capture", json={"count": 5, "interval": 60})
    wait_until(lambda: client.get("/api/status").json()["job"]["phase"] == "waiting")
    assert client.post("/api/capture", json={}).status_code == 409
    assert client.post("/api/video/start", json={}).status_code == 409
    assert client.post("/api/capture/cancel").json() == {"cancelled": True}
    job = finish()
    assert job["cancelled"] and job["done"] == 1


def test_full_disk(client):
    client.app.state.camera.min_free_bytes = 1 << 80
    response = client.post("/api/capture", json={})
    assert response.status_code == 503 and "space" in response.json()["detail"]
    assert client.get("/api/status").json()["state"] == "idle"


def test_video(client):
    name = client.post("/api/video/start", json={"fps": 50}).json()["file"]
    assert client.get("/api/status").json()["video"]["fps"] == 50
    assert client.post("/api/video/stop").json() == {"file": name}
    assert client.post("/api/video/stop").status_code == 409


def test_video_stops_by_itself(client):
    client.post("/api/video/start", json={"duration": 0.1})
    wait_until(lambda: client.get("/api/status").json()["state"] == "idle")


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/capture", {"count": 0}),
        ("/api/capture", {"type": "selfie"}),
        ("/api/video/start", {"fps": 1000}),
        ("/api/zoom", {"factor": 100}),
        ("/api/system/power", {"action": "explode"}),
    ],
)
def test_invalid_input(client, path, body):
    assert client.post(path, json=body).status_code == 422


def test_files(client, captures):
    Image.new("RGB", (800, 600), "navy").save(captures / "a.jpg")
    (captures / "b.dng").write_bytes(b"raw")
    (captures / ".hidden.jpg").write_bytes(b"partial")
    kinds = {f["name"]: f["kind"] for f in client.get("/api/files").json()["files"]}
    assert kinds == {"a.jpg": "image", "b.dng": "raw"}

    thumbnail = client.get("/api/files/a.jpg/thumbnail")
    assert Image.open(io.BytesIO(thumbnail.content)).size == (360, 270)
    assert client.get("/api/files/b.dng/thumbnail").status_code == 415

    assert "inline" in client.get("/api/files/a.jpg").headers["content-disposition"]
    download = client.get("/api/files/a.jpg?download=true")
    assert "attachment" in download.headers["content-disposition"]

    archive = client.post("/api/files/zip", data={"name": ["a.jpg", "b.dng"]})
    with zipfile.ZipFile(io.BytesIO(archive.content)) as content:
        assert content.testzip() is None
        assert content.read("b.dng") == b"raw"
    assert client.post("/api/files/zip", data={"name": "nope"}).status_code == 404

    deleted = client.post("/api/files/delete", json={"names": ["a.jpg", "gone.jpg"]})
    assert deleted.json() == {"deleted": 1}
    assert visible(captures) == ["b.dng"]


@pytest.mark.parametrize("name", ["..%2Fsecret.txt", "..%5Csecret.txt", ".astrocam-state.json"])
def test_files_outside_the_captures_are_unreachable(client, captures, name):
    (captures.parent / "secret.txt").write_text("secret")
    assert client.get(f"/api/files/{name}").status_code == 404
    assert client.delete(f"/api/files/{name}").status_code in (404, 405)
    assert (captures.parent / "secret.txt").exists()


def test_other_websites_cannot_control_the_camera(client):
    evil = {"Origin": "http://evil.example"}
    assert client.post("/api/capture", json={}, headers=evil).status_code == 403
    own = {"Origin": "http://testserver"}
    assert client.post("/api/zoom", json={"factor": 2}, headers=own).status_code == 200


def test_system(client):
    data = client.get("/api/system").json()
    assert data["disk"]["free"] > 0


def test_stream_skips_frames_for_slow_clients_and_ends_on_shutdown():
    async def scenario():
        hub = FrameHub()
        hub.write(b"1")
        frames = hub.frames()
        assert await anext(frames) == b"1"
        hub.write(b"2")
        hub.write(b"3")
        await asyncio.sleep(0)
        assert await anext(frames) == b"3"
        assert hub.viewers == 1
        hub.shutdown()
        assert [f async for f in frames] == []
        assert hub.viewers == 0

    asyncio.run(scenario())
