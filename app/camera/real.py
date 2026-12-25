"""The Raspberry Pi camera, driven through picamera2."""

from __future__ import annotations

import logging
import os
import time
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any

from picamera2 import Picamera2
from picamera2.encoders import H264Encoder, MJPEGEncoder
from picamera2.outputs import FfmpegOutput, FileOutput

from app.camera import controls
from app.camera.base import Camera, CameraError, CaptureCancelled, CaptureJob

logger = logging.getLogger(__name__)

PREVIEW_SIZE = (1280, 960)
VIDEO_SIZE = (1920, 1080)
VIDEO_SIZE_FAST = (1280, 960)
VIDEO_BITRATE = 20_000_000
STREAM_FPS = 15
MAX_EXPOSURE = 200_000_000


def pick_sensor_mode(
    modes: list[dict[str, Any]], size: tuple[int, int], fps: float
) -> dict[str, Any] | None:
    """Choose the sensor mode for an output size and frame rate.

    Prefers the widest field of view, then the least data, so that the live view shows
    the same field as a photo.  libcamera's own choice for 1280x960 on the HQ Camera is
    the centre crop, which makes framing impossible.
    """
    usable = [m for m in modes if "size" in m and "fps" in m]
    if not usable:
        return None
    fast = [m for m in usable if m["fps"] >= fps - 0.5]
    if not fast:
        top = max(m["fps"] for m in usable)
        fast = [m for m in usable if m["fps"] == top]
    large = [m for m in fast if m["size"][0] >= size[0] and m["size"][1] >= size[1]]

    def rank(mode: dict[str, Any]) -> tuple[int, int, int]:
        width, height = mode["size"]
        _, _, crop_w, crop_h = mode.get("crop_limits") or (0, 0, width, height)
        return crop_w * crop_h, -width * height, mode.get("bit_depth", 0)

    return max(large or fast, key=rank)


def crop_for_zoom(
    field: tuple[int, int, int, int], aspect: float, zoom: tuple[float, float, float]
) -> tuple[int, int, int, int]:
    """Sensor rectangle for a zoom (factor, x, y) inside the full field of view."""
    left, top, width, height = field
    view_w, view_h = min(width, height * aspect), min(height, width / aspect)
    left, top = left + (width - view_w) / 2, top + (height - view_h) / 2
    factor, x, y = zoom
    crop_w, crop_h = view_w / factor, view_h / factor
    return (
        int(left + x * view_w - crop_w / 2) & ~1,
        int(top + y * view_h - crop_h / 2) & ~1,
        int(crop_w) & ~1,
        int(crop_h) & ~1,
    )


class RealCamera(Camera):
    def __init__(self, capture_dir: Path, state_file: Path) -> None:
        super().__init__(capture_dir, state_file)
        self._cam = Picamera2()
        try:
            self.model = self._cam.camera_properties.get("Model", "unknown")
            # Reads every mode once, which reconfigures the camera: only now, before it runs.
            self._modes = list(self._cam.sensor_modes)
            self._available = set(self._cam.camera_controls)
            self._adapt_meta()
            self._video_fps: float | None = None
            self._size = PREVIEW_SIZE
            self._start_preview()
        except Exception:
            self._cam.close()
            raise
        logger.info("Camera %s started", self.model)

    def _adapt_meta(self) -> None:
        """Limit the controls to what the connected sensor offers."""
        self.meta = {
            k: v for k, v in self.meta.items() if k in self._available or k in controls.APP_CONTROLS
        }
        for key in ("AnalogueGain", "LensPosition"):
            if key in self.meta:
                low, high = self._cam.camera_controls[key][:2]
                self.meta[key] |= {"min": round(low, 2), "max": round(high, 2)}
        limits = [
            value
            for mode in self._modes
            for value in mode.get("exposure_limits", ())
            if isinstance(value, int)
        ]
        if limits and "ExposureTime" in self.meta:
            self.meta["ExposureTime"]["max"] = min(MAX_EXPOSURE, max(limits))
        self._settings = controls.coerce_settings(self._settings, self.meta)
        for key, default in (("AfMode", 0), ("LensPosition", 0.0)):
            if key in self.meta:
                self._settings.setdefault(key, default)

    # -- Controls -----------------------------------------------------------------

    def _controls(
        self, settings: dict[str, Any], frame: tuple[int, int] | None = None
    ) -> dict[str, Any]:
        """Translate settings into libcamera controls.

        A fixed exposure, gain or colour gain silently switches the matching automatic
        off, so those are left out while it is on.  ``frame`` is the range of frame
        durations; without it, frames last exactly as long as the exposure.
        """
        out = {k: v for k, v in settings.items() if k in self._available}
        exposure = out.get("ExposureTime", 0)
        if out.get("AeEnable"):
            out.pop("ExposureTime", None)
            out.pop("AnalogueGain", None)
        if out.get("AwbEnable"):
            out.pop("ColourGains", None)
        if out.get("AfMode"):
            out.pop("LensPosition", None)
        if "FrameDurationLimits" in self._available:
            out["FrameDurationLimits"] = frame or (max(exposure, 100), max(exposure, 100))
        return out

    def _live_controls(self) -> dict[str, Any]:
        settings = self.settings
        if self._video_fps:
            duration = round(1_000_000 / self._video_fps)
            settings["ExposureTime"] = min(settings["ExposureTime"], duration)
            return self._controls(settings, (duration, duration))
        max_gain = self.meta.get("AnalogueGain", {}).get("max", 1.0)
        exposure, gain = controls.preview_exposure(settings, max_gain)
        settings |= {"ExposureTime": exposure, "AnalogueGain": gain}
        shortest = controls.PREVIEW_FRAME_DURATION
        if settings.get("AeEnable"):
            return self._controls(settings, (shortest, controls.FAST_PREVIEW_EXPOSURE))
        duration = max(shortest, exposure)
        return self._controls(settings, (duration, duration))

    def _push_controls(self) -> None:
        self._cam.set_controls(self._live_controls())

    def _push_zoom(self) -> None:
        if "ScalerCrop" not in self._available:
            return
        field = self._cam.camera_controls["ScalerCrop"][1]
        aspect = self._size[0] / self._size[1]
        self._cam.set_controls({"ScalerCrop": crop_for_zoom(tuple(field), aspect, self._zoom)})

    # -- Live view ----------------------------------------------------------------

    def _halt(self) -> None:
        """Stop the camera and all encoders. Safe to call in any state."""
        self._cam.cancel_all_and_flush()
        self._cam.stop()
        self._cam.stop_encoder()

    def _sensor(self, size: tuple[int, int], fps: float) -> dict[str, Any]:
        mode = pick_sensor_mode(self._modes, size, fps)
        if mode is None:
            return {}
        return {"output_size": mode["size"], "bit_depth": mode["bit_depth"]}

    def _start_preview(self) -> None:
        self._video_fps = None
        self._size = PREVIEW_SIZE
        fps = 1_000_000 / controls.PREVIEW_FRAME_DURATION
        self._cam.configure(
            self._cam.create_preview_configuration(
                main={"size": PREVIEW_SIZE, "format": "YUV420"},
                raw=None,
                sensor=self._sensor(PREVIEW_SIZE, fps),
                controls=self._live_controls(),
            )
        )
        self._cam.start_encoder(MJPEGEncoder(), FileOutput(self.hub), name="main")
        self._cam.start()
        if self._zoom[0] > 1:
            self._push_zoom()

    # -- Photos -------------------------------------------------------------------

    def _begin_stills(self, job: CaptureJob) -> None:
        self._freeze_automatics(job)
        self._halt()
        size = self._cam.sensor_resolution
        self._cam.configure(
            self._cam.create_still_configuration(
                main={"size": size},
                raw={"size": size},
                # A second buffer lets the next exposure run while this one is saved.
                buffer_count=2 if job.count > 1 else 1,
                # After a pause, start a new frame rather than using a stored one.
                queue=job.interval == 0,
                controls=self._controls(job.settings),
            )
        )
        self._cam.start()

    def _freeze_automatics(self, job: CaptureJob) -> None:
        """Use what the automatics settled on in the live view.

        They would have to start over in still mode and spoil the first frames.
        """
        settings = job.settings
        if not (settings.get("AeEnable") or settings.get("AwbEnable")):
            return
        metadata = self._cam.wait(self._cam.capture_metadata(wait=False), timeout=5)
        if settings.get("AeEnable"):
            settings["ExposureTime"] = int(metadata["ExposureTime"])
            settings["AnalogueGain"] = float(metadata["AnalogueGain"])
            settings["AeEnable"] = False
        if settings.get("AwbEnable") and "ColourGains" in metadata:
            settings["ColourGains"] = tuple(metadata["ColourGains"])
            settings["AwbEnable"] = False

    def _next_request(self, job: CaptureJob):
        """Wait for the next frame, but give up as soon as the user cancels."""
        pending = self._cam.capture_request(wait=False)
        # The sensor may finish up to two frames before the one we get.
        deadline = time.monotonic() + 3 * job.exposure + 20
        while True:
            try:
                return self._cam.wait(pending, timeout=0.2)
            except FutureTimeout:
                if job.cancel.is_set():
                    raise CaptureCancelled from None
                if time.monotonic() > deadline:
                    raise CameraError("The camera did not deliver a frame") from None

    def _take_still(self, job: CaptureJob, base: Path) -> list[Path]:
        wanted = job.settings["ExposureTime"]
        request = self._next_request(job)
        try:
            # The first frame can still carry the old exposure; never save that one.
            for _ in range(2 if job.done == 0 else 0):
                actual = request.get_metadata().get("ExposureTime", wanted)
                if abs(actual - wanted) <= max(100, wanted * 0.05):
                    break
                logger.info("Skipping frame with exposure %s instead of %s", actual, wanted)
                request.release()
                request = None
                job.enter("exposing")
                request = self._next_request(job)
            job.enter("saving")
            files = [self._save(base.with_name(base.name + ".jpg"), request, raw=False)]
            if job.raw:
                files.append(self._save(base.with_name(base.name + ".dng"), request, raw=True))
            return files
        finally:
            if request is not None:
                request.release()

    @staticmethod
    def _save(path: Path, request: Any, raw: bool) -> Path:
        """Write under a hidden name first so that no half-written file is ever listed."""
        partial = path.with_name("." + path.name)
        try:
            if raw:
                request.save_dng(str(partial))
            else:
                request.save("main", str(partial))
            os.replace(partial, path)
        finally:
            partial.unlink(missing_ok=True)
        return path

    def _end_stills(self) -> None:
        self._halt()
        self._start_preview()

    # -- Video --------------------------------------------------------------------

    def _begin_video(self, path: Path, fps: float) -> float:
        mode = pick_sensor_mode(self._modes, VIDEO_SIZE, fps)
        size = VIDEO_SIZE
        if mode:
            fps = min(fps, mode["fps"])
            if mode["size"][0] < VIDEO_SIZE[0] or mode["size"][1] < VIDEO_SIZE[1]:
                size = VIDEO_SIZE_FAST
        self._halt()
        self._video_fps = fps
        self._size = size
        lores = (640, round(640 * size[1] / size[0]) & ~1)
        self._cam.configure(
            self._cam.create_video_configuration(
                main={"size": size, "format": "YUV420"},
                lores={"size": lores, "format": "YUV420"},
                raw=None,
                sensor=self._sensor(size, fps),
                controls=self._live_controls(),
            )
        )
        stream = MJPEGEncoder()
        stream.frame_skip_count = max(1, round(fps / STREAM_FPS))
        video = H264Encoder(bitrate=VIDEO_BITRATE, framerate=fps)
        self._cam.start_encoder(stream, FileOutput(self.hub), name="lores")
        self._cam.start_encoder(video, FfmpegOutput(str(path)), name="main")
        self._cam.start()
        if self._zoom[0] > 1:
            self._push_zoom()
        return round(fps, 1)

    def _end_video(self) -> None:
        self._halt()
        self._start_preview()

    def _close(self) -> None:
        try:
            self._halt()
        finally:
            self._cam.close()
        logger.info("Camera closed")
