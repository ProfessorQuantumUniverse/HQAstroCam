"""A stand-in for picamera2 that enforces the rules the real library has.

Checked against picamera2 0.3.39: configuring a running camera raises, unknown controls
raise, configure() forgets earlier controls, and encoders need a stream that exists.
"""

from __future__ import annotations

import sys
import threading
import types
from concurrent.futures import CancelledError
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path

HQ_MODES = [
    {"size": (1332, 990), "bit_depth": 10, "fps": 120.05, "crop_limits": (696, 528, 2664, 1980)},
    {"size": (2028, 1080), "bit_depth": 12, "fps": 50.03, "crop_limits": (0, 440, 4056, 2160)},
    {"size": (2028, 1520), "bit_depth": 12, "fps": 40.01, "crop_limits": (0, 0, 4056, 3040)},
    {"size": (4056, 3040), "bit_depth": 12, "fps": 10.0, "crop_limits": (0, 0, 4056, 3040)},
]
for mode in HQ_MODES:
    mode["exposure_limits"] = (60, 667244877, None)


class Request:
    def __init__(self, cam, metadata):
        self.cam, self.metadata = cam, metadata
        cam.open_requests += 1

    def get_metadata(self):
        return self.metadata

    def save(self, name, path):
        assert name == "main"
        Path(path).write_bytes(b"\xff\xd8\xff jpeg")

    def save_dng(self, path):
        Path(path).write_bytes(b"II*\0 dng")

    def release(self):
        self.cam.open_requests -= 1


class Job:
    def __init__(self):
        self.done = threading.Event()
        self.result = self.error = None

    def finish(self, result=None, error=None):
        self.result, self.error = result, error
        self.done.set()


class Picamera2:
    instance: Picamera2
    sensor_resolution = (4056, 3040)
    camera_properties = {"Model": "imx477"}

    def __init__(self):
        Picamera2.instance = self
        self.sensor_modes = HQ_MODES
        self.camera_controls = {
            "AeEnable": (False, True, None),
            "AwbEnable": (False, True, None),
            "ExposureTime": (60, 667244877, None),
            "AnalogueGain": (1.0, 22.26, None),
            "ColourGains": (0.0, 32.0, None),
            "Brightness": (-1.0, 1.0, 0.0),
            "Contrast": (0.0, 32.0, 1.0),
            "Saturation": (0.0, 32.0, 1.0),
            "Sharpness": (0.0, 16.0, 1.0),
            "NoiseReductionMode": (0, 4, 0),
            "FrameDurationLimits": (100, 1000000000, None),
            "ScalerCrop": ((0, 0, 64, 64), (0, 0, 4056, 3040), (0, 0, 4056, 3040)),
        }
        self.started = False
        self.closed = False
        self.config = None
        self.configs = []
        self.active = {}
        self.encoders = []
        self.jobs = []
        self.open_requests = 0
        self.block = False  # frames never arrive
        self.stale_frames = 0  # frames that still carry the old exposure
        self.fail_video = False

    def _make(self, kind, **options):
        self._check(options.get("controls", {}))
        return {"kind": kind, **options}

    def create_preview_configuration(self, **options):
        return self._make("preview", **options)

    def create_still_configuration(self, **options):
        return self._make("still", **options)

    def create_video_configuration(self, **options):
        if self.fail_video:
            raise RuntimeError("no such mode")
        return self._make("video", **options)

    def configure(self, config):
        assert not self.started, "Camera must be stopped before configuring"
        assert not self.encoders, "Encoder left running"
        self.config = config
        self.configs.append(config)
        self.active = dict(config["controls"])

    def _check(self, values):
        for name in values:
            assert name in self.camera_controls, f"Control {name} is not advertised"

    def set_controls(self, values):
        self._check(values)
        self.active.update(values)

    def start(self):
        assert self.config
        self.started = True

    def stop(self):
        self.started = False

    def close(self):
        self.stop()
        self.closed = True

    def start_encoder(self, encoder, output, name):
        assert self.config.get(name), f"Encode stream {name} was not defined"
        encoder.name, encoder.output = name, output
        self.encoders.append(encoder)
        if hasattr(output, "path"):
            Path(output.path).write_bytes(b"video")

    def stop_encoder(self):
        self.encoders.clear()

    def capture_metadata(self, wait):
        job = Job()
        job.finish({"ExposureTime": 123456, "AnalogueGain": 3.0, "ColourGains": (2.1, 1.9)})
        return job

    def capture_request(self, wait):
        assert self.started and wait is False
        job = Job()
        if self.block:
            self.jobs.append(job)
            return job
        exposure = self.active["ExposureTime"]
        if self.stale_frames:
            self.stale_frames -= 1
            exposure = 33_000
        job.finish(Request(self, {"ExposureTime": exposure}))
        return job

    def wait(self, job, timeout=None):
        if not job.done.wait(timeout):
            raise FutureTimeout
        if job.error:
            raise job.error
        return job.result

    def cancel_all_and_flush(self):
        for job in self.jobs:
            job.finish(error=CancelledError())
        self.jobs.clear()


class Encoder:
    def __init__(self, bitrate=None, framerate=None):
        self.bitrate, self.framerate, self.frame_skip_count = bitrate, framerate, 1


class H264Encoder(Encoder):
    pass


class MJPEGEncoder(Encoder):
    pass


class FileOutput:
    def __init__(self, file):
        self.file = file


class FfmpegOutput:
    def __init__(self, path):
        self.path = path


def install(monkeypatch) -> None:
    package = types.ModuleType("picamera2")
    package.Picamera2 = Picamera2
    package.__spec__ = types.SimpleNamespace(name="picamera2")
    encoders = types.ModuleType("picamera2.encoders")
    encoders.H264Encoder, encoders.MJPEGEncoder = H264Encoder, MJPEGEncoder
    outputs = types.ModuleType("picamera2.outputs")
    outputs.FileOutput, outputs.FfmpegOutput = FileOutput, FfmpegOutput
    for module in (package, encoders, outputs):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.delitem(sys.modules, "app.camera.real", raising=False)
