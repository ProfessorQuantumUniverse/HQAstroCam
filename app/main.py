"""HTTP API and web interface."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from app import __version__, config, network, system
from app.camera import Camera, CameraBusy, CameraError, create_camera
from app.files import CaptureStore, media_type

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


class SettingsBody(BaseModel):
    settings: dict[str, Any]


class PresetBody(BaseModel):
    preset: str


class NewPresetBody(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class ZoomBody(BaseModel):
    factor: float = Field(ge=1, le=16)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)


class CaptureBody(BaseModel):
    type: Literal["photo", "light", "dark", "flat", "bias"] = "photo"
    count: int = Field(1, ge=1, le=9999)
    interval: float = Field(0, ge=0, le=3600)
    raw: bool = False


class VideoBody(BaseModel):
    fps: int = Field(30, ge=1, le=120)
    duration: float = Field(0, ge=0, le=86400)


class NamesBody(BaseModel):
    names: list[str] = Field(min_length=1, max_length=20000)


class WifiBody(BaseModel):
    ssid: str = Field(min_length=1, max_length=32)
    password: str = Field("", max_length=63)


class PowerBody(BaseModel):
    action: Literal["poweroff", "reboot"]


class FreshStaticFiles(StaticFiles):
    """Browsers must revalidate, or they mix old scripts with new pages after an update."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


async def same_origin_only(request: Request) -> None:
    """Stop other websites from operating the camera through the user's browser."""
    origin = request.headers.get("origin")
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and origin
        and urlsplit(origin).netloc != request.headers.get("host")
    ):
        raise HTTPException(403, "Cross-origin request refused")


def create_app(captures: Path | None = None) -> FastAPI:
    captures = captures or config.captures_dir()
    captures.mkdir(parents=True, exist_ok=True)
    store = CaptureStore(captures)
    # Beside the captures and hidden, because that is the one place surely writable.
    state_file = captures / ".astrocam-state.json"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.camera = create_camera(captures, state_file)
        logger.info("HQAstroCam %s ready, captures in %s", __version__, captures)
        yield
        app.state.camera.close()

    app = FastAPI(
        title="HQAstroCam",
        version=__version__,
        lifespan=lifespan,
        dependencies=[Depends(same_origin_only)],
    )

    def camera() -> Camera:
        return app.state.camera

    @app.exception_handler(CameraBusy)
    async def busy(_: Request, exc: CameraBusy) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(CameraError)
    async def camera_error(_: Request, exc: CameraError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(network.NetworkError)
    async def network_error(_: Request, exc: network.NetworkError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.exception_handler(FileNotFoundError)
    async def missing(_: Request, exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse({"detail": "File not found"}, status_code=404)

    # Endpoints that touch the camera, disk or network are plain functions: FastAPI runs
    # them in a thread, so a slow one never stalls the live view or other requests.

    # -- Live view and status -----------------------------------------------------

    @app.get("/stream")
    async def stream() -> StreamingResponse:
        async def parts() -> AsyncIterator[bytes]:
            async for frame in camera().hub.frames():
                head = f"Content-Type: image/jpeg\r\nContent-Length: {len(frame)}\r\n\r\n"
                yield b"--frame\r\n" + head.encode() + frame + b"\r\n"

        return StreamingResponse(
            parts(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        return camera().status() | {"version": __version__}

    @app.get("/api/system")
    def system_info() -> dict[str, Any]:
        return system.info(captures)

    @app.post("/api/system/power")
    def power(body: PowerBody) -> dict[str, str]:
        try:
            system.power(body.action)
        except OSError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"action": body.action}

    # -- Settings -----------------------------------------------------------------

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return {
            "settings": camera().settings,
            "meta": camera().meta,
            "presets": camera().presets(),
        }

    @app.post("/api/settings")
    def update_settings(body: SettingsBody) -> dict[str, Any]:
        return {"settings": camera().apply_settings(body.settings)}

    @app.post("/api/preset")
    def apply_preset(body: PresetBody) -> dict[str, Any]:
        try:
            return {"settings": camera().apply_preset(body.preset)}
        except KeyError as exc:
            raise HTTPException(404, "Unknown preset") from exc

    @app.post("/api/presets", status_code=201)
    def save_preset(body: NewPresetBody) -> dict[str, Any]:
        try:
            key = camera().save_preset(body.label)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"key": key, "presets": camera().presets()}

    @app.delete("/api/presets/{key}")
    def delete_preset(key: str) -> dict[str, Any]:
        try:
            camera().delete_preset(key)
        except KeyError as exc:
            raise HTTPException(404, "Only saved presets can be deleted") from exc
        return {"presets": camera().presets()}

    @app.post("/api/zoom")
    def zoom(body: ZoomBody) -> dict[str, float]:
        return camera().set_zoom(body.factor, body.x, body.y)

    # -- Capture ------------------------------------------------------------------

    @app.post("/api/capture", status_code=202)
    def capture(body: CaptureBody) -> dict[str, Any]:
        return camera().start_capture(body.type, body.count, body.interval, body.raw).as_dict()

    @app.post("/api/capture/cancel")
    def cancel_capture() -> dict[str, bool]:
        return {"cancelled": camera().cancel_capture()}

    @app.post("/api/video/start")
    def start_video(body: VideoBody) -> dict[str, str]:
        return {"file": camera().start_video(body.fps, body.duration).name}

    @app.post("/api/video/stop")
    def stop_video() -> dict[str, str]:
        path = camera().stop_video()
        if path is None:
            raise HTTPException(409, "Not recording")
        return {"file": path.name}

    # -- Files --------------------------------------------------------------------

    @app.get("/api/files")
    def list_files() -> dict[str, Any]:
        return {"files": store.list()}

    @app.post("/api/files/delete")
    def delete_files(body: NamesBody) -> dict[str, int]:
        deleted = 0
        for name in body.names:
            try:
                store.delete(name)
                deleted += 1
            except FileNotFoundError:
                continue  # already gone, which is what the user wanted
        return {"deleted": deleted}

    @app.post("/api/files/zip")
    async def zip_files(request: Request) -> StreamingResponse:
        """Takes a plain HTML form so that the browser itself handles the download."""
        form = parse_qs((await request.body()).decode(errors="replace"))
        names = form.get("name", [])
        if not names:
            raise HTTPException(422, "No files selected")
        return StreamingResponse(
            store.zip(names),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="hqastrocam.zip"'},
        )

    @app.get("/api/files/{name}")
    def get_file(name: str, download: bool = False) -> FileResponse:
        return FileResponse(
            store.path(name),
            filename=name,
            media_type=media_type(name),
            content_disposition_type="attachment" if download else "inline",
        )

    @app.get("/api/files/{name}/thumbnail")
    def thumbnail(name: str) -> FileResponse:
        try:
            path = store.thumbnail(name)
        except FileNotFoundError:
            raise
        except (OSError, ValueError) as exc:
            raise HTTPException(415, "No thumbnail for this file") from exc
        return FileResponse(path, headers={"Cache-Control": "max-age=86400"})

    @app.delete("/api/files/{name}")
    def delete_file(name: str) -> dict[str, str]:
        store.delete(name)
        return {"deleted": name}

    # -- Network ------------------------------------------------------------------

    @app.get("/api/network")
    def network_status() -> dict[str, Any]:
        return network.get_status()

    @app.get("/api/network/scan")
    def network_scan() -> dict[str, Any]:
        return {"networks": network.scan_wifi()}

    @app.post("/api/network/connect")
    def network_connect(body: WifiBody) -> dict[str, Any]:
        network.connect_wifi(body.ssid, body.password)
        return network.get_status()

    @app.post("/api/network/hotspot")
    def hotspot_on() -> dict[str, Any]:
        network.enable_hotspot()
        return network.get_status()

    @app.delete("/api/network/hotspot")
    def hotspot_off() -> dict[str, Any]:
        network.disable_hotspot()
        return network.get_status()

    # -- Web interface ------------------------------------------------------------

    app.mount("/", FreshStaticFiles(directory=config.STATIC_DIR, html=True), name="ui")
    return app


app = create_app()
