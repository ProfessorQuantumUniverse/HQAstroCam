"""Wi-Fi, hotspot and Ethernet through NetworkManager's nmcli."""

from __future__ import annotations

import logging
import os
import re
import shutil
import socket
import subprocess
from typing import Any

from app import config

logger = logging.getLogger(__name__)

HOTSPOT_SSID = config.get("ASTROCAM_SSID", "HQAstroCam")
HOTSPOT_PASSWORD = config.get("ASTROCAM_HOTSPOT_PW")
WIFI_INTERFACE = config.get("ASTROCAM_WIFI_IF", "wlan0")
HOTSPOT_CONNECTION = "Hotspot"


class NetworkError(RuntimeError):
    """nmcli refused or failed; the message is meant for the user."""


def privileged(command: list[str]) -> list[str]:
    """Prefix sudo unless we are root. install.sh allows exactly the commands we use."""
    if getattr(os, "geteuid", lambda: 0)() == 0 or shutil.which("sudo") is None:
        return command
    return ["sudo", "-n", *command]


def _run(command: list[str], timeout: int = 10) -> tuple[int, str, str]:
    """Run a command and return (exit code, stdout, stderr)."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return -1, "", f"{command[0]} is not installed"
    except subprocess.TimeoutExpired:
        return -2, "", "Timed out"
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def _nmcli(*args: str, timeout: int = 15) -> tuple[int, str, str]:
    return _run(privileged([shutil.which("nmcli") or "nmcli", *args]), timeout)


def _change(*args: str, timeout: int = 15) -> None:
    code, _, error = _nmcli(*args, timeout=timeout)
    if code != 0:
        # Never log the arguments: they can contain a Wi-Fi password.
        logger.error("NetworkManager refused a change (exit code %d)", code)
        raise NetworkError(error or "NetworkManager reported an error")


def split_terse(line: str) -> list[str]:
    """Split a line of ``nmcli -t`` output, in which a backslash escapes : and itself."""
    fields = [""]
    characters = iter(line)
    for char in characters:
        if char == "\\":
            fields[-1] += next(characters, "")
        elif char == ":":
            fields.append("")
        else:
            fields[-1] += char
    return fields


def get_status() -> dict[str, Any]:
    """Current connections. ``mode`` names the most useful one."""
    code, out, error = _nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device")
    connected: dict[str, str] = {}
    hotspot = False
    for line in out.splitlines() if code == 0 else []:
        fields = split_terse(line)
        if len(fields) < 4 or fields[2] != "connected":
            continue
        device, kind, _, connection = fields[:4]
        if kind == "wifi" and connection.startswith(HOTSPOT_CONNECTION):
            hotspot = hotspot or device == WIFI_INTERFACE
        elif kind in ("wifi", "ethernet"):
            connected.setdefault(kind, connection)

    mode = "hotspot" if hotspot else next((k for k in ("ethernet", "wifi") if k in connected), None)
    return {
        "available": code == 0,
        "error": None if code == 0 else error,
        "mode": mode or "offline",
        "wifi": connected.get("wifi"),
        "ethernet": "ethernet" in connected,
        "hotspot": hotspot,
        "hotspot_ssid": HOTSPOT_SSID,
        # Shown before switching: afterwards this client has lost its connection.
        "hotspot_password": HOTSPOT_PASSWORD,
        "addresses": _addresses(),
        "hostname": socket.gethostname(),
    }


def _addresses() -> list[str]:
    code, out, _ = _run(["ip", "-4", "-o", "addr", "show", "scope", "global"])
    return re.findall(r"inet (\d+(?:\.\d+){3})", out) if code == 0 else []


def enable_hotspot() -> None:
    if len(HOTSPOT_PASSWORD) < 8:
        raise NetworkError("Set ASTROCAM_HOTSPOT_PW (8+ characters) in /etc/astrocam.conf first")
    _nmcli("connection", "delete", HOTSPOT_CONNECTION)  # drop outdated credentials
    _change(
        "device", "wifi", "hotspot",
        "ifname", WIFI_INTERFACE,
        "con-name", HOTSPOT_CONNECTION,
        "ssid", HOTSPOT_SSID,
        "password", HOTSPOT_PASSWORD,
        timeout=30,
    )  # fmt: skip
    logger.info("Hotspot %s enabled", HOTSPOT_SSID)


def disable_hotspot() -> None:
    _change("connection", "down", HOTSPOT_CONNECTION)


def scan_wifi() -> list[dict[str, Any]]:
    """Visible networks, strongest first, each name once."""
    code, out, error = _nmcli(
        "-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID",
        "device", "wifi", "list", "ifname", WIFI_INTERFACE, "--rescan", "yes",
        timeout=30,
    )  # fmt: skip
    if code != 0:
        raise NetworkError(error or "Scan failed")
    networks: dict[str, dict[str, Any]] = {}
    for line in out.splitlines():
        fields = split_terse(line)
        if len(fields) != 4 or not fields[3]:
            continue
        in_use, signal, security, ssid = fields
        entry = networks.setdefault(
            ssid, {"ssid": ssid, "signal": 0, "secure": security not in ("", "--"), "in_use": False}
        )
        entry["signal"] = max(entry["signal"], int(signal) if signal.isdigit() else 0)
        entry["in_use"] = entry["in_use"] or in_use == "*"
    return sorted(networks.values(), key=lambda n: n["signal"], reverse=True)


def connect_wifi(ssid: str, password: str = "") -> None:
    """Join a network.

    If that fails while the hotspot was on, the hotspot comes back; otherwise a mistyped
    password in the field would lock the user out.
    """
    was_hotspot = get_status()["hotspot"]
    arguments = ["device", "wifi", "connect", ssid]
    if password:
        arguments += ["password", password]
    try:
        _change(*arguments, "ifname", WIFI_INTERFACE, timeout=45)
    except NetworkError:
        if was_hotspot:
            enable_hotspot()
        raise
    logger.info("Connected to Wi-Fi %s", ssid)


def disconnect_wifi() -> None:
    _change("device", "disconnect", WIFI_INTERFACE)
