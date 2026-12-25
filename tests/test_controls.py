from __future__ import annotations

import pytest

from app.camera.controls import (
    CONTROL_META,
    PRESETS,
    coerce_settings,
    format_exposure,
    preview_exposure,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"AeEnable": 1}, {"AeEnable": True}),
        ({"ExposureTime": "2000"}, {"ExposureTime": 2000}),
        ({"ExposureTime": 1}, {"ExposureTime": 100}),
        ({"AnalogueGain": 999}, {"AnalogueGain": 22.26}),
        ({"ColourGains": [1.5, "1.8"]}, {"ColourGains": (1.5, 1.8)}),
        ({"ColourGains": [1.5]}, {}),
        ({"NoiseReductionMode": "2"}, {"NoiseReductionMode": 2}),
        ({"NoiseReductionMode": 9}, {}),
        ({"AnalogueGain": "bright"}, {}),
        ({"AnalogueGain": float("nan")}, {}),
        ({"ExposureTime": float("inf")}, {}),
        ({"Nonsense": 1}, {}),
    ],
)
def test_coerce(raw, expected):
    assert coerce_settings(raw) == expected


def test_presets_are_valid():
    for preset in PRESETS.values():
        assert coerce_settings(preset["settings"]) == preset["settings"]
        assert preset["settings"].keys() <= CONTROL_META.keys()


def test_preview_gain_stays_in_range():
    assert preview_exposure({"ExposureTime": 30_000_000, "AnalogueGain": 8.0}, 22.26) == (
        500_000,
        22.26,
    )
    assert preview_exposure({"ExposureTime": 1000, "AnalogueGain": 8.0}, 22.26) == (1000, 8.0)


@pytest.mark.parametrize(
    ("us", "text"),
    [(30_000_000, "30s"), (2_500_000, "2.5s"), (10_000, "10ms"), (100, "100us")],
)
def test_format_exposure(us, text):
    assert format_exposure(us) == text
