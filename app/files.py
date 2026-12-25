"""The capture folder: listing, thumbnails, deleting and ZIP download."""

from __future__ import annotations

import mimetypes
import os
import threading
import zipfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

THUMB_DIR = ".thumbs"
THUMB_SIZE = (360, 270)
RAW_SUFFIXES = {".dng"}
CHUNK = 1024 * 1024

mimetypes.add_type("image/x-adobe-dng", ".dng")


def media_type(name: str) -> str:
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def _kind(name: str) -> str:
    if Path(name).suffix.lower() in RAW_SUFFIXES:
        return "raw"
    kind = media_type(name).split("/")[0]
    return kind if kind in ("image", "video") else "other"


class CaptureStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        # Decoding 12 MP photos is heavy: one at a time leaves the Pi room for the camera.
        self._thumb_lock = threading.Lock()

    def list(self) -> list[dict[str, Any]]:
        """All captures, newest first. Hidden files are work in progress."""
        entries = []
        with os.scandir(self.root) as scan:
            for entry in scan:
                if entry.name.startswith(".") or not entry.is_file():
                    continue
                stat = entry.stat()
                entries.append(
                    {
                        "name": entry.name,
                        "size": stat.st_size,
                        "mtime": stat.st_mtime,
                        "kind": _kind(entry.name),
                    }
                )
        return sorted(entries, key=lambda e: (e["mtime"], e["name"]), reverse=True)

    def path(self, name: str) -> Path:
        """Resolve a file name; anything that is not a plain capture does not exist."""
        path = self.root / name
        if (
            not name
            or name.startswith(".")
            or any(c in name for c in "/\\:\0")
            or path.is_symlink()
            or not path.is_file()
        ):
            raise FileNotFoundError(name)
        return path

    def delete(self, name: str) -> None:
        self.path(name).unlink()
        self._thumb_path(name).unlink(missing_ok=True)

    def _thumb_path(self, name: str) -> Path:
        return self.root / THUMB_DIR / f"{name}.jpg"

    def thumbnail(self, name: str) -> Path:
        """Path of a cached thumbnail; raises OSError if the file is not a photo."""
        source = self.path(name)
        thumb = self._thumb_path(name)
        with self._thumb_lock:
            if thumb.exists() and thumb.stat().st_mtime >= source.stat().st_mtime:
                return thumb
            thumb.parent.mkdir(exist_ok=True)
            partial = thumb.with_suffix(".tmp")
            with Image.open(source) as image:
                image.draft("RGB", THUMB_SIZE)  # lets the JPEG decoder skip most of the work
                ImageOps.fit(image.convert("RGB"), THUMB_SIZE).save(partial, "JPEG", quality=80)
            os.replace(partial, thumb)
        return thumb

    def zip(self, names: Iterable[str]) -> Iterator[bytes]:
        """Stream an uncompressed ZIP without writing it to the SD card first."""
        paths = [self.path(name) for name in dict.fromkeys(names)]
        return self._zip(paths)

    @staticmethod
    def _zip(paths: list[Path]) -> Iterator[bytes]:
        sink = _Sink()
        with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED) as archive:
            for path in paths:
                info = zipfile.ZipInfo.from_file(path, path.name, strict_timestamps=False)
                with path.open("rb") as source, archive.open(info, "w", force_zip64=True) as target:
                    while chunk := source.read(CHUNK):
                        target.write(chunk)
                        yield sink.take()
        yield sink.take()


class _Sink:
    """Write-only target that hands its content over piece by piece."""

    def __init__(self) -> None:
        self._parts: list[bytes] = []

    def write(self, data: bytes) -> int:
        self._parts.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data, self._parts = b"".join(self._parts), []
        return data
