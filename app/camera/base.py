"""Shared camera behaviour: settings, presets, capture sequences and recordings.

Subclasses only implement the hooks at the end of :class:`Camera`.  Long work runs in a
background thread and is reported through :meth:`Camera.status`, because an HTTP request
that stays open for a 200 s exposure does not survive a flaky Wi-Fi link in the field.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.camera import controls
from app.camera.stream import FrameHub

logger = logging.getLogger(__name__)

FRAME_TYPES = ("photo", "light", "dark", "flat", "bias")
MIN_FREE_BYTES = 300_000_000


class CameraError(RuntimeError):
    """The camera could not do what was asked."""


class CameraBusy(CameraError):
    """The camera is exposing or recording."""


class CaptureCancelled(Exception):
    """Raised inside the capture thread when the user cancels."""


@dataclass
class CaptureJob:
    """A photo or a sequence of photos."""

    frame_type: str
    count: int
    interval: float
    raw: bool
    settings: dict[str, Any]
    stamp: str = field(default_factory=lambda: time.strftime("%Y%m%d_%H%M%S"))
    done: int = 0
    phase: str = "preparing"
    phase_started: float = field(default_factory=time.monotonic)
    files: list[str] = field(default_factory=list)
    error: str | None = None
    cancelled: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)

    @property
    def exposure(self) -> float:
        """Exposure time in seconds."""
        return self.settings["ExposureTime"] / 1e6

    def enter(self, phase: str) -> None:
        self.phase = phase
        self.phase_started = time.monotonic()

    def as_dict(self) -> dict[str, Any]:
        return {
            "type": self.frame_type,
            "count": self.count,
            "done": self.done,
            "interval": self.interval,
            "phase": self.phase,
            "phase_elapsed": round(time.monotonic() - self.phase_started, 2),
            "exposure": self.exposure,
            "last_file": next((f for f in reversed(self.files) if f.endswith(".jpg")), None),
            "cancelled": self.cancelled,
            "error": self.error,
        }


@dataclass
class Recording:
    path: Path
    fps: float
    duration: float
    started: float = field(default_factory=time.monotonic)
    stop: threading.Event = field(default_factory=threading.Event)

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started


class Camera:
    """Base class of the real and the demo camera."""

    demo = False
    model = "unknown"

    def __init__(self, capture_dir: Path, state_file: Path, error: str | None = None) -> None:
        self.capture_dir = capture_dir
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = state_file
        self.error = error
        self.hub = FrameHub()
        self.meta = copy.deepcopy(controls.CONTROL_META)
        self.files_rev = 0
        self.min_free_bytes = MIN_FREE_BYTES
        self._zoom = (1.0, 0.5, 0.5)
        self._settings = dict(controls.DEFAULT_SETTINGS)
        self._user_presets: dict[str, dict[str, Any]] = {}
        # _state guards the bookkeeping below and is only held briefly.
        # _hardware guards mode switches of the camera, which can take seconds.
        self._state = threading.RLock()
        self._hardware = threading.RLock()
        self._state_name = "idle"
        self._job: CaptureJob | None = None
        self._recording: Recording | None = None
        self._thread: threading.Thread | None = None
        self._load_state()

    # -- Settings -----------------------------------------------------------------

    @property
    def settings(self) -> dict[str, Any]:
        with self._state:
            return dict(self._settings)

    def apply_settings(self, new: dict[str, Any]) -> dict[str, Any]:
        coerced = controls.coerce_settings(new, self.meta)
        with self._state:
            self._settings.update(coerced)
            self._save_state()
            exposing = self._state_name == "capturing"
        # A running sequence keeps its own settings; the preview picks these up afterwards.
        if coerced and not exposing:
            with self._hardware:
                self._push_controls()
        return self.settings

    def presets(self) -> dict[str, dict[str, Any]]:
        with self._state:
            builtin = {k: {**v, "custom": False} for k, v in controls.PRESETS.items()}
            custom = {k: {**v, "custom": True} for k, v in self._user_presets.items()}
        return builtin | custom

    def apply_preset(self, key: str) -> dict[str, Any]:
        preset = self.presets().get(key)
        if preset is None:
            raise KeyError(key)
        return self.apply_settings(preset["settings"])

    def save_preset(self, label: str) -> str:
        """Store the current settings under a name; the same name overwrites."""
        slug = re.sub(r"\W+", "_", label.lower()).strip("_")
        if not slug:
            raise ValueError("The preset needs a name with letters or digits")
        key = f"user_{slug}"
        with self._state:
            self._user_presets[key] = {"label": label.strip(), "settings": dict(self._settings)}
            self._save_state()
        return key

    def delete_preset(self, key: str) -> None:
        with self._state:
            del self._user_presets[key]
            self._save_state()

    def _load_state(self) -> None:
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            self._settings.update(controls.coerce_settings(state.get("settings", {})))
            for key, preset in state.get("presets", {}).items():
                self._user_presets[key] = {
                    "label": str(preset["label"]),
                    "settings": controls.coerce_settings(preset["settings"]),
                }
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("Ignoring unreadable state file %s: %s", self.state_file, exc)

    def _save_state(self) -> None:
        state = {"settings": self._settings, "presets": self._user_presets}
        partial = self.state_file.with_suffix(".tmp")
        try:
            partial.write_text(json.dumps(state, indent=2), encoding="utf-8")
            os.replace(partial, self.state_file)
        except OSError as exc:
            logger.warning("Could not save settings: %s", exc)

    # -- Zoom ---------------------------------------------------------------------

    def set_zoom(self, factor: float, x: float = 0.5, y: float = 0.5) -> dict[str, float]:
        """Magnify the live view around a point (0..1). Photos are never cropped."""
        factor = min(max(factor, 1.0), 16.0)
        half = 0.5 / factor
        x, y = (min(max(v, half), 1 - half) for v in (x, y))
        with self._state:
            self._zoom = (factor, x, y)
            exposing = self._state_name == "capturing"
        if not exposing:
            with self._hardware:
                self._push_zoom()
        return {"factor": factor, "x": x, "y": y}

    # -- Photos -------------------------------------------------------------------

    def start_capture(
        self, frame_type: str = "photo", count: int = 1, interval: float = 0.0, raw: bool = False
    ) -> CaptureJob:
        if frame_type not in FRAME_TYPES:
            raise ValueError(f"Unknown frame type: {frame_type}")
        self._check_space()
        with self._state:
            self._claim("capturing")
            job = CaptureJob(frame_type, count, interval, raw, dict(self._settings))
            self._job = job
            self._thread = threading.Thread(
                target=self._run_capture, args=(job,), name="capture", daemon=True
            )
            self._thread.start()
        return job

    def cancel_capture(self) -> bool:
        with self._state:
            if self._state_name != "capturing" or self._job is None:
                return False
            self._job.cancel.set()
            return True

    def _run_capture(self, job: CaptureJob) -> None:
        try:
            with self._hardware:
                self._begin_stills(job)
            for index in range(1, job.count + 1):
                if index > 1 and job.interval > 0:
                    job.enter("waiting")
                    if job.cancel.wait(job.interval):
                        raise CaptureCancelled
                if job.cancel.is_set():
                    raise CaptureCancelled
                self._check_space()
                job.enter("exposing")
                files = self._take_still(job, self._still_path(job, index))
                job.files += [f.name for f in files]
                job.done = index
                self.files_rev += 1
        except CaptureCancelled:
            job.cancelled = True
        except Exception as exc:
            logger.exception("Capture failed")
            job.error = str(exc) or type(exc).__name__
        finally:
            try:
                with self._hardware:
                    self._end_stills()
            except Exception as exc:
                logger.exception("Could not restart the live view")
                self.error = f"Live view failed: {exc}"
            job.enter("finished")
            with self._state:
                self._state_name = "idle"
            # Settings changed while the live view was restarting would be lost otherwise.
            if self.settings != job.settings and self.error is None:
                try:
                    with self._hardware:
                        self._push_controls()
                except Exception:
                    logger.exception("Could not apply settings")

    def _still_path(self, job: CaptureJob, index: int) -> Path:
        """A new file path without extension."""
        name = f"{job.frame_type}_{job.stamp}"
        if job.frame_type != "photo" or job.count > 1:
            exposure = controls.format_exposure(job.settings["ExposureTime"])
            name += f"_{exposure}_g{job.settings['AnalogueGain']:.1f}_{index:04d}"
        return self._unused(name)

    def _unused(self, name: str) -> Path:
        candidate, attempt = name, 1
        while any((self.capture_dir / (candidate + s)).exists() for s in (".jpg", ".dng", ".mp4")):
            attempt += 1
            candidate = f"{name}-{attempt}"
        return self.capture_dir / candidate

    # -- Video --------------------------------------------------------------------

    def start_video(self, fps: float = 30, duration: float = 0) -> Path:
        """Start recording; ``duration`` in seconds, 0 records until stopped."""
        self._check_space()
        with self._state:
            self._claim("recording")
        path = self._unused(time.strftime("video_%Y%m%d_%H%M%S")).with_suffix(".mp4")
        try:
            with self._hardware:
                actual_fps = self._begin_video(path, fps)
        except Exception as exc:
            logger.exception("Could not start recording")
            self._restore_preview()
            with self._state:
                self._state_name = "idle"
            raise CameraError(f"Could not start recording: {exc}") from exc
        recording = Recording(path, actual_fps, duration)
        with self._state:
            self._recording = recording
        threading.Thread(
            target=self._watch_recording, args=(recording,), name="recording", daemon=True
        ).start()
        return path

    def stop_video(self) -> Path | None:
        with self._state:
            recording, self._recording = self._recording, None
        if recording is None:
            return None
        recording.stop.set()
        self._restore_preview()
        self.files_rev += 1
        with self._state:
            self._state_name = "idle"
        return recording.path

    def _restore_preview(self) -> None:
        try:
            with self._hardware:
                self._end_video()
        except Exception as exc:
            logger.exception("Could not restart the live view")
            self.error = f"Live view failed: {exc}"

    def _watch_recording(self, recording: Recording) -> None:
        """Stop when the requested duration is over or the disk is nearly full."""
        while not recording.stop.wait(0.2):
            timed_out = recording.duration and recording.elapsed >= recording.duration
            if timed_out or self._free_bytes() < self.min_free_bytes:
                self.stop_video()
                return

    # -- Status -------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        with self._state:
            job, recording = self._job, self._recording
            state = self._state_name
        return {
            "state": state,
            "demo": self.demo,
            "model": self.model,
            "error": self.error,
            "job": job.as_dict() if job else None,
            "video": {
                "file": recording.path.name,
                "fps": recording.fps,
                "elapsed": round(recording.elapsed, 1),
                "duration": recording.duration,
            }
            if recording
            else None,
            "zoom": dict(zip(("factor", "x", "y"), self._zoom, strict=True)),
            "files_rev": self.files_rev,
        }

    def close(self) -> None:
        self.hub.shutdown()
        self.cancel_capture()
        if self._thread:
            self._thread.join(timeout=5)
        self.stop_video()
        with self._hardware:
            self._close()

    def _claim(self, state: str) -> None:
        if self._state_name != "idle":
            raise CameraBusy(f"The camera is {self._state_name}")
        self._state_name = state

    def _free_bytes(self) -> int:
        return shutil.disk_usage(self.capture_dir).free

    def _check_space(self) -> None:
        if self._free_bytes() < self.min_free_bytes:
            raise CameraError("Not enough free disk space")

    # -- Hooks --------------------------------------------------------------------

    def _push_controls(self) -> None:
        """Send the current settings to the running live view or recording."""
        raise NotImplementedError

    def _push_zoom(self) -> None:
        raise NotImplementedError

    def _begin_stills(self, job: CaptureJob) -> None:
        raise NotImplementedError

    def _take_still(self, job: CaptureJob, base: Path) -> list[Path]:
        """Expose one frame; raise CaptureCancelled if ``job.cancel`` is set meanwhile."""
        raise NotImplementedError

    def _end_stills(self) -> None:
        """Return to the live view, whatever happened before."""
        raise NotImplementedError

    def _begin_video(self, path: Path, fps: float) -> float:
        """Start recording and return the frame rate actually used."""
        raise NotImplementedError

    def _end_video(self) -> None:
        """Return to the live view, whatever happened before."""
        raise NotImplementedError

    def _close(self) -> None:
        raise NotImplementedError
