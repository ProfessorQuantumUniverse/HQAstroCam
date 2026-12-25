"""Runtime configuration from the environment and /etc/astrocam.conf."""

from __future__ import annotations

import os
from pathlib import Path

CONFIG_FILE = Path("/etc/astrocam.conf")
STATIC_DIR = Path(__file__).parent / "static"


def parse_config(text: str) -> dict[str, str]:
    """Parse KEY=value lines; blank lines and # comments are ignored."""
    config: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            config[key.strip()] = value.strip()
    return config


def _load() -> dict[str, str]:
    try:
        return parse_config(CONFIG_FILE.read_text(encoding="utf-8"))
    except OSError:
        return {}


_file_config = _load()


def get(key: str, default: str = "") -> str:
    """Environment first, then the config file, then the default."""
    return os.environ.get(key) or _file_config.get(key) or default


def captures_dir() -> Path:
    """Where captures go; falls back to ./captures outside a real installation."""
    if configured := get("ASTROCAM_CAPTURES"):
        return Path(configured)
    installed = Path("/var/lib/astrocam/captures")
    if installed.is_dir() and os.access(installed, os.W_OK):
        return installed
    return Path(__file__).parent.parent / "captures"
