"""Camera access: a picamera2 implementation and a simulated one for development."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path

from app.camera.base import Camera, CameraBusy, CameraError
from app.camera.mock import MockCamera

__all__ = ["Camera", "CameraBusy", "CameraError", "MockCamera", "create_camera"]

logger = logging.getLogger(__name__)


def create_camera(capture_dir: Path, state_file: Path) -> Camera:
    """Open the real camera, or the demo camera if there is none.

    When picamera2 is installed but the camera cannot be opened, the reason is kept
    in ``error`` so the UI can say so instead of quietly showing fake stars.
    """
    if importlib.util.find_spec("picamera2") is None:
        logger.warning("picamera2 not installed - running in demo mode")
        return MockCamera(capture_dir, state_file)
    try:
        from app.camera.real import RealCamera

        return RealCamera(capture_dir, state_file)
    except Exception as exc:
        logger.exception("Could not open the camera - running in demo mode")
        return MockCamera(capture_dir, state_file, error=f"Camera not available: {exc}")
