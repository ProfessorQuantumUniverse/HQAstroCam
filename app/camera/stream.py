"""Hands live-view frames from the camera thread to any number of HTTP clients."""

from __future__ import annotations

import asyncio
import io
import threading
from collections.abc import AsyncIterator


class FrameHub(io.BufferedIOBase):
    """Keeps only the newest JPEG frame.

    Slow clients skip frames instead of queueing them, so the live view never lags
    behind, and waiting clients cost no threads.  It is a file object because
    picamera2's FileOutput writes to one.
    """

    def __init__(self) -> None:
        self.frame: bytes | None = None
        self._lock = threading.Lock()
        self._clients: dict[asyncio.Event, asyncio.AbstractEventLoop] = {}
        self._done = False

    def writable(self) -> bool:
        return True

    def write(self, buf) -> int:  # type: ignore[override]
        self.frame = bytes(buf)
        self._wake()
        return len(self.frame)

    @property
    def viewers(self) -> int:
        return len(self._clients)

    def shutdown(self) -> None:
        """End all streams so that the server can stop."""
        self._done = True
        self._wake()

    def _wake(self) -> None:
        with self._lock:
            clients = list(self._clients.items())
        for event, loop in clients:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:  # the client's event loop has been closed
                with self._lock:
                    self._clients.pop(event, None)

    async def frames(self) -> AsyncIterator[bytes]:
        event = asyncio.Event()
        with self._lock:
            self._clients[event] = asyncio.get_running_loop()
        try:
            if self.frame and not self._done:
                yield self.frame
            while not self._done:
                await event.wait()
                event.clear()
                if self.frame and not self._done:
                    yield self.frame
        finally:
            with self._lock:
                self._clients.pop(event, None)
