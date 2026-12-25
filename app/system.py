"""Health of the Raspberry Pi, and shutting it down."""

from __future__ import annotations

import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any

from app.network import privileged

TEMPERATURE = Path("/sys/class/thermal/thermal_zone0/temp")
THROTTLED = Path("/sys/devices/platform/soc/soc:firmware/get_throttled")


def _read(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def info(captures: Path) -> dict[str, Any]:
    temperature = _read(TEMPERATURE)
    throttled = _read(THROTTLED)
    disk = shutil.disk_usage(captures)
    return {
        "hostname": socket.gethostname(),
        "cpu_temp": round(int(temperature) / 1000, 1) if temperature else None,
        # Bit 0: the supply voltage is too low right now.
        "undervoltage": bool(int(throttled, 16) & 1) if throttled else False,
        "disk": {"total": disk.total, "free": disk.free},
    }


def power(action: str) -> None:
    """Shut down or restart the Pi. ``action`` is "poweroff" or "reboot"."""
    if action not in ("poweroff", "reboot"):
        raise ValueError(action)
    result = subprocess.run(
        privileged(["/usr/bin/systemctl", action]), capture_output=True, text=True, timeout=15
    )
    if result.returncode:
        raise OSError(result.stderr.strip() or f"{action} failed")
