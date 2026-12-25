"""A simulated camera so that the app runs without a Raspberry Pi."""

from __future__ import annotations

import io
import math
import random
import threading
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.camera import controls
from app.camera.base import Camera, CaptureCancelled, CaptureJob

SIZE = (1280, 960)
FRAME_INTERVAL = 0.1
# Demo exposures end early so that trying a 30 s preset stays bearable.
MAX_DEMO_EXPOSURE = 5.0


def render_sky(seed: int = 7) -> Image.Image:
    """A star field with a faint band of nebulosity, exposed for the default settings."""
    rng = random.Random(seed)
    width, height = SIZE
    glow = Image.new("RGB", (width // 8, height // 8))
    for _ in range(170):
        along = rng.uniform(-0.1, 1.1)
        x = along * glow.width
        y = glow.height * (0.85 - 0.7 * along) + rng.gauss(0, glow.height * 0.09)
        radius = rng.uniform(3, 11)
        tint = rng.choice([(26, 17, 21), (17, 19, 30), (32, 17, 15)])
        blob = Image.new("RGB", glow.size)
        box = [x - radius, y - radius * 0.7, x + radius, y + radius * 0.7]
        ImageDraw.Draw(blob).ellipse(box, fill=tuple(c // 3 for c in tint))
        glow = ImageChops.add(glow, blob)
    glow = glow.filter(ImageFilter.GaussianBlur(4)).resize(SIZE, Image.Resampling.BICUBIC)

    stars = Image.new("RGB", SIZE)
    draw = ImageDraw.Draw(stars)
    for _ in range(900):
        x, y = rng.uniform(0, width), rng.uniform(0, height)
        light = min(1.0, 0.12 + rng.paretovariate(1.6) * 0.09)
        tint = rng.choice([(255, 255, 255), (200, 215, 255), (255, 226, 190), (255, 205, 165)])
        radius = 0.5 + 2.6 * light**2
        fill = tuple(int(c * light) for c in tint)
        draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=fill)
    halo = stars.filter(ImageFilter.GaussianBlur(5)).point(lambda v: min(255, v * 2))
    return ImageChops.add(ImageChops.add(stars.filter(ImageFilter.GaussianBlur(0.8)), halo), glow)


class MockCamera(Camera):
    demo = True
    model = "demo"

    def __init__(self, capture_dir: Path, state_file: Path, error: str | None = None) -> None:
        super().__init__(capture_dir, state_file, error)
        self._sky = render_sky()
        self._cache: tuple[tuple, Image.Image] | None = None
        self._stop = threading.Event()
        self._streamer = threading.Thread(target=self._stream, name="demo-view", daemon=True)
        self._streamer.start()

    def _expose(self, settings: dict) -> Image.Image:
        """Scale the sky by exposure and gain, relative to the default settings."""
        light = settings["ExposureTime"] * settings["AnalogueGain"] / 16_000_000
        level = min(6.0, 0.35 + 0.65 * math.sqrt(light))
        red, blue = settings["ColourGains"]
        gains = (level * red / 1.5, level, level * blue / 1.5)
        lut = [min(255, int(3 + v * g)) for g in gains for v in range(256)]
        return self._sky.point(lut)

    def _render(self) -> bytes:
        settings, zoom = self.settings, self._zoom
        exposure, gain = controls.preview_exposure(settings, 22.26)
        settings |= {"ExposureTime": exposure, "AnalogueGain": gain}
        key = (tuple(settings.items()), zoom)
        if self._cache and self._cache[0] == key:
            image = self._cache[1]
        else:
            image = self._expose(settings)
            factor, x, y = zoom
            if factor > 1:
                w, h = SIZE[0] / factor, SIZE[1] / factor
                left, top = x * SIZE[0] - w / 2, y * SIZE[1] - h / 2
                image = image.resize(SIZE, box=(left, top, left + w, top + h))
            self._cache = (key, image)
        # A little atmospheric jitter shows that the view is live.
        image = ImageChops.offset(image, random.randint(-1, 1), random.randint(-1, 1))
        return self._encode(image, 80)

    @staticmethod
    def _encode(image: Image.Image, quality: int) -> bytes:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=quality)
        return buffer.getvalue()

    def _stream(self) -> None:
        while not self._stop.wait(FRAME_INTERVAL):
            if self.hub.viewers and self._state_name != "capturing":
                self.hub.write(self._render())

    def _push_controls(self) -> None:
        pass

    def _push_zoom(self) -> None:
        pass

    def _begin_stills(self, job: CaptureJob) -> None:
        pass

    def _take_still(self, job: CaptureJob, base: Path) -> list[Path]:
        if job.cancel.wait(min(job.exposure, MAX_DEMO_EXPOSURE)):
            raise CaptureCancelled
        job.enter("saving")
        image = Image.new("RGB", SIZE, (3, 3, 3))
        if job.frame_type not in ("dark", "bias"):
            image = self._expose(job.settings)
        ImageDraw.Draw(image).text((16, 16), "HQAstroCam demo", fill=(150, 60, 50))
        files = [base.with_name(base.name + ".jpg")]
        files[0].write_bytes(self._encode(image, 92))
        if job.raw:
            files.append(base.with_name(base.name + ".dng"))
            files[1].write_bytes(b"HQAstroCam demo - not a real DNG\n")
        return files

    def _end_stills(self) -> None:
        pass

    def _begin_video(self, path: Path, fps: float) -> float:
        path.write_bytes(b"")
        return fps

    def _end_video(self) -> None:
        pass

    def _close(self) -> None:
        self._stop.set()
        self._streamer.join(timeout=2)
