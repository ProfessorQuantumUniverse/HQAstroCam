from __future__ import annotations

import pytest

from app import network
from app.config import parse_config


@pytest.fixture()
def nmcli(monkeypatch):
    """Answer nmcli calls by prefix; records every call."""
    calls: list[list[str]] = []
    answers: dict[str, tuple[int, str, str]] = {}

    def run(command, timeout=10):
        words = command[command.index("nmcli") + 1 :] if "nmcli" in command else command
        calls.append(words)
        text = " ".join(words)
        return next((a for key, a in answers.items() if key in text), (0, "", ""))

    monkeypatch.setattr(network, "_run", run)
    monkeypatch.setattr(network.shutil, "which", lambda name: name if name == "sudo" else None)
    monkeypatch.setattr(network, "HOTSPOT_PASSWORD", "starlight99")
    run.calls, run.answers = calls, answers
    return run


def test_split_terse():
    assert network.split_terse(r"*:80:WPA2:My\:Net\\5G") == ["*", "80", "WPA2", r"My:Net\5G"]
    assert network.split_terse("a::") == ["a", "", ""]


def test_scan(nmcli):
    nmcli.answers["wifi list"] = (
        0, ":40:WPA2:Home\\: 5G\n*:70:WPA2:Home\\: 5G\n:90::Cafe\n:10:WPA2:", "",
    )  # fmt: skip
    assert network.scan_wifi() == [
        {"ssid": "Cafe", "signal": 90, "secure": False, "in_use": False},
        {"ssid": "Home: 5G", "signal": 70, "secure": True, "in_use": True},
    ]


def test_status(nmcli):
    nmcli.answers["CONNECTION device"] = (
        0, "wlan0:wifi:connected:Hotspot\nlo:loopback:connected (externally):lo", "",
    )  # fmt: skip
    nmcli.answers["addr show"] = (0, "3: wlan0 inet 10.42.0.1/24 brd 10.42.0.255", "")
    status = network.get_status()
    assert status["mode"] == "hotspot"
    assert status["addresses"] == ["10.42.0.1"]


def test_status_without_networkmanager(nmcli):
    nmcli.answers["CONNECTION device"] = (-1, "", "nmcli is not installed")
    status = network.get_status()
    assert status["mode"] == "offline" and not status["available"]


def test_open_network_needs_no_password(nmcli):
    network.connect_wifi("Cafe")
    assert "password" not in nmcli.calls[-1]


def test_wrong_password_brings_the_hotspot_back(nmcli):
    nmcli.answers["CONNECTION device"] = (0, "wlan0:wifi:connected:Hotspot", "")
    nmcli.answers["wifi connect"] = (4, "", "Secrets were required")
    with pytest.raises(network.NetworkError, match="Secrets"):
        network.connect_wifi("Home", "wrong")
    assert nmcli.calls[-1][:3] == ["device", "wifi", "hotspot"]


def test_hotspot_needs_a_password(nmcli, monkeypatch):
    monkeypatch.setattr(network, "HOTSPOT_PASSWORD", "")
    with pytest.raises(network.NetworkError, match="ASTROCAM_HOTSPOT_PW"):
        network.enable_hotspot()


def test_sudo_is_used_without_root(monkeypatch):
    monkeypatch.setattr(network.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(network.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert network.privileged(["nmcli"]) == ["sudo", "-n", "nmcli"]


def test_parse_config():
    assert parse_config("# x=1\nA=b=c\n\n B = My Pi \n") == {"A": "b=c", "B": "My Pi"}
