"""The picamera2 driver, run against a strict fake of the library."""

from __future__ import annotations

import pytest

from app.camera import CameraBusy, CameraError, create_camera
from tests import fake_picamera2
from tests.conftest import wait_until


@pytest.fixture()
def cam(monkeypatch, captures):
    fake_picamera2.install(monkeypatch)
    camera = create_camera(captures, captures / ".state.json")
    assert not camera.demo, camera.error
    camera.min_free_bytes = 0
    yield camera
    camera.close()


@pytest.fixture()
def lib(cam):
    return fake_picamera2.Picamera2.instance


def idle(cam):
    wait_until(lambda: cam.status()["state"] == "idle")
    return cam.status()["job"]


def stills(lib):
    return [c for c in lib.configs if c["kind"] == "still"]


def test_preview_uses_the_full_field_of_view(lib):
    assert lib.config["kind"] == "preview"
    assert lib.config["sensor"]["output_size"] == (2028, 1520)
    assert lib.started and len(lib.encoders) == 1


def test_fast_preview_trades_exposure_for_gain(cam, lib):
    cam.apply_settings({"ExposureTime": 2_000_000, "AnalogueGain": 2})
    assert lib.active["ExposureTime"] == 500_000
    assert lib.active["AnalogueGain"] == pytest.approx(8)
    cam.apply_settings({"FastPreview": False})
    assert lib.active["ExposureTime"] == 2_000_000
    assert lib.active["FrameDurationLimits"] == (2_000_000, 2_000_000)


def test_automatic_exposure_is_not_overridden(cam, lib):
    lib.active.clear()
    cam.apply_settings({"AeEnable": True, "AwbEnable": True})
    assert lib.active["AeEnable"] is True
    assert not {"ExposureTime", "AnalogueGain", "ColourGains"} & lib.active.keys()


def test_photo_uses_the_chosen_exposure(cam, lib, captures):
    cam.apply_settings({"ExposureTime": 30_000_000, "AnalogueGain": 8})
    cam.start_capture(raw=True)
    job = idle(cam)
    assert job["error"] is None
    (config,) = stills(lib)
    assert config["controls"]["ExposureTime"] == 30_000_000
    assert config["controls"]["AnalogueGain"] == 8
    assert config["controls"]["FrameDurationLimits"] == (30_000_000, 30_000_000)
    names = sorted(p.suffix for p in captures.iterdir() if not p.name.startswith("."))
    assert names == [".dng", ".jpg"]
    assert lib.config["kind"] == "preview" and lib.started
    assert lib.open_requests == 0


def test_frames_with_the_old_exposure_are_skipped(cam, lib):
    lib.stale_frames = 1
    cam.start_capture()
    assert idle(cam)["done"] == 1
    assert lib.open_requests == 0


def test_automatics_are_frozen_for_photos(cam, lib):
    cam.apply_settings({"AeEnable": True, "AwbEnable": True})
    cam.start_capture()
    assert idle(cam)["error"] is None
    used = stills(lib)[0]["controls"]
    assert used["ExposureTime"] == 123456 and used["ColourGains"] == (2.1, 1.9)
    assert used["AeEnable"] is False
    assert cam.settings["AeEnable"] is True


def test_sequence_configures_the_camera_once(cam, lib):
    cam.start_capture("light", count=4, raw=True)
    job = idle(cam)
    assert job["done"] == 4
    assert len(stills(lib)) == 1


def test_cancel_during_a_long_exposure(cam, lib):
    lib.block = True
    cam.start_capture()
    wait_until(lambda: lib.jobs)
    assert cam.cancel_capture()
    job = idle(cam)
    assert job["cancelled"] and job["done"] == 0
    assert lib.config["kind"] == "preview" and lib.started


def test_settings_changed_during_a_capture_reach_the_preview(cam, lib):
    lib.block = True
    cam.start_capture()
    wait_until(lambda: lib.jobs)
    cam.apply_settings({"ExposureTime": 20_000})
    assert lib.active["ExposureTime"] == 4_000_000
    cam.cancel_capture()
    idle(cam)
    wait_until(lambda: lib.active["ExposureTime"] == 20_000)


@pytest.mark.parametrize(
    ("fps", "sensor", "size"),
    [
        (30, (2028, 1520), (1920, 1080)),
        (50, (2028, 1080), (1920, 1080)),
        (100, (1332, 990), (1280, 960)),
    ],
)
def test_video_frame_rate(cam, lib, fps, sensor, size):
    cam.start_video(fps)
    assert lib.config["sensor"]["output_size"] == sensor
    assert lib.config["main"]["size"] == size
    duration = round(1_000_000 / fps)
    assert lib.active["FrameDurationLimits"] == (duration, duration)
    assert lib.active["ExposureTime"] <= duration
    # The live view keeps running next to the recording.
    assert {e.name for e in lib.encoders} == {"main", "lores"}
    cam.stop_video()
    assert lib.config["kind"] == "preview"


def test_photo_during_a_recording_is_refused(cam, lib):
    path = cam.start_video(30)
    with pytest.raises(CameraBusy):
        cam.start_capture()
    assert path.read_bytes() == b"video"
    assert cam.stop_video() == path


def test_failed_recording_returns_to_the_preview(cam, lib):
    lib.fail_video = True
    with pytest.raises(CameraError, match="no such mode"):
        cam.start_video(30)
    assert cam.status()["state"] == "idle"
    assert lib.config["kind"] == "preview" and lib.started


def test_zoom_crops_the_sensor(cam, lib):
    cam.set_zoom(4)
    assert lib.active["ScalerCrop"] == (1520, 1140, 1012, 760)
    assert cam.set_zoom(4, 0, 1) == {"factor": 4, "x": 0.125, "y": 0.875}
    assert lib.active["ScalerCrop"] == (0, 2280, 1012, 760)


def test_controls_match_the_sensor(cam):
    assert "AfMode" not in cam.meta  # the HQ Camera has no autofocus
    assert cam.meta["ExposureTime"]["max"] == 200_000_000


def test_broken_camera_falls_back_to_demo_and_says_why(monkeypatch, captures):
    fake_picamera2.install(monkeypatch)
    monkeypatch.setattr(
        fake_picamera2.Picamera2, "configure", lambda *_: (_ for _ in ()).throw(OSError("cable"))
    )
    camera = create_camera(captures, captures / ".state.json")
    assert camera.demo and "cable" in camera.error
    assert fake_picamera2.Picamera2.instance.closed
    camera.close()
