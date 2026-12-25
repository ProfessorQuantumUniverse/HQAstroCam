"""Camera controls: defaults, UI metadata, presets and validation."""

from __future__ import annotations

import logging
import math
from typing import Any

logger = logging.getLogger(__name__)

# With "FastPreview" on, the live view never exposes longer than this (µs).
FAST_PREVIEW_EXPOSURE = 500_000
# Live view frame duration (µs): 20 fps is smooth enough for focusing and easy on Wi-Fi.
PREVIEW_FRAME_DURATION = 50_000

DEFAULT_SETTINGS: dict[str, Any] = {
    "AeEnable": False,
    "AwbEnable": False,
    "ExposureTime": 4_000_000,
    "AnalogueGain": 4.0,
    "ColourGains": (1.5, 1.5),
    "Brightness": 0.0,
    "Contrast": 1.0,
    "Saturation": 1.0,
    "Sharpness": 1.0,
    "NoiseReductionMode": 2,
    "FastPreview": True,
}

# Controls handled by HQAstroCam itself, never sent to libcamera.
APP_CONTROLS = {"FastPreview"}

CONTROL_META: dict[str, dict[str, Any]] = {
    "AeEnable": {"label": "Auto exposure", "type": "bool"},
    "AwbEnable": {"label": "Auto white balance", "type": "bool"},
    "ExposureTime": {"label": "Exposure", "type": "int", "min": 100, "max": 200_000_000},
    "AnalogueGain": {"label": "Gain", "type": "float", "min": 1.0, "max": 22.26, "step": 0.1},
    "ColourGains": {
        "label": "Colour gains",
        "type": "tuple2",
        "min": 0.1,
        "max": 8.0,
        "step": 0.05,
    },
    "Brightness": {"label": "Brightness", "type": "float", "min": -1.0, "max": 1.0, "step": 0.05},
    "Contrast": {"label": "Contrast", "type": "float", "min": 0.0, "max": 4.0, "step": 0.05},
    "Saturation": {"label": "Saturation", "type": "float", "min": 0.0, "max": 4.0, "step": 0.05},
    "Sharpness": {"label": "Sharpness", "type": "float", "min": 0.0, "max": 8.0, "step": 0.1},
    "NoiseReductionMode": {
        "label": "Noise reduction",
        "type": "select",
        "options": {0: "Off", 1: "Fast", 2: "High quality", 3: "Minimal", 4: "ZSL"},
    },
    "AfMode": {
        "label": "Autofocus",
        "type": "select",
        "options": {0: "Manual", 1: "Auto", 2: "Continuous"},
    },
    "LensPosition": {
        "label": "Lens position",
        "type": "float",
        "min": 0.0,
        "max": 32.0,
        "step": 0.1,
        "hint": "0 is infinity",
    },
    "FastPreview": {
        "label": "Fast live view",
        "type": "bool",
        "hint": "Caps the live view at 0.5 s. Photos always use the full exposure.",
    },
}


def _preset(label: str, exposure: int, gain: float, **extra: Any) -> dict[str, Any]:
    settings = {
        "AeEnable": False,
        "AwbEnable": False,
        "ExposureTime": exposure,
        "AnalogueGain": gain,
        "ColourGains": (1.5, 1.5),
        "NoiseReductionMode": 2,
        "Contrast": 1.0,
        "Saturation": 1.0,
    }
    return {"label": label, "settings": settings | extra}


PRESETS: dict[str, dict[str, Any]] = {
    "deep_sky": _preset("Deep sky", 30_000_000, 8.0, Saturation=1.2),
    "milky_way": _preset(
        "Milky Way", 15_000_000, 16.0, ColourGains=(1.8, 1.4), Contrast=1.1, Saturation=1.3
    ),
    "planetary": _preset("Moon & planets", 10_000, 2.0, NoiseReductionMode=1, Contrast=1.2),
    "lucky_imaging": _preset("Lucky imaging", 10_000, 6.0, NoiseReductionMode=0, Saturation=0.8),
}


def coerce_settings(
    raw: dict[str, Any], meta: dict[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Convert JSON values to the types libcamera expects and clamp them to their range.

    Unknown controls and values that make no sense are dropped, not guessed.
    """
    meta = CONTROL_META if meta is None else meta
    out: dict[str, Any] = {}
    for key, value in raw.items():
        info = meta.get(key)
        if info is None:
            continue
        try:
            coerced = _coerce(value, info)
        except (TypeError, ValueError, OverflowError) as exc:
            logger.warning("Ignoring invalid value for %s: %s", key, exc)
        else:
            out[key] = coerced
    return out


def _coerce(value: Any, info: dict[str, Any]) -> Any:
    kind = info["type"]
    if kind == "bool":
        return bool(value)
    if kind == "select":
        choice = int(value)
        if choice not in info["options"]:
            raise ValueError(f"{choice} is not an option")
        return choice
    if kind == "tuple2":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("expected two numbers")
        return tuple(_number(v, info) for v in value)
    number = _number(value, info)
    return int(number) if kind == "int" else number


def _number(value: Any, info: dict[str, Any]) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    return min(max(number, info["min"]), info["max"])


def preview_exposure(settings: dict[str, Any], max_gain: float) -> tuple[int, float]:
    """Exposure and gain for the live view.

    A 30 s exposure would mean one live frame every 30 s, so the fast preview shortens
    it and makes up for the lost light with gain as far as the sensor allows.
    """
    exposure, gain = settings["ExposureTime"], settings["AnalogueGain"]
    if settings.get("FastPreview", True) and exposure > FAST_PREVIEW_EXPOSURE:
        gain = min(max_gain, gain * exposure / FAST_PREVIEW_EXPOSURE)
        exposure = FAST_PREVIEW_EXPOSURE
    return exposure, gain


def format_exposure(us: int) -> str:
    """Short exposure text for file names: 30s, 2.5s, 10ms, 100us."""
    if us >= 1_000_000:
        return f"{us / 1e6:.4g}s"
    if us >= 1_000:
        return f"{us / 1e3:.4g}ms"
    return f"{us}us"
