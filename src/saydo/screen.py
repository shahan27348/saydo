"""Screen capture: grab, shrink, encode, and remember the scale.

The model sees a smaller image (longest side `max_side`). `Shot.to_screen`
maps a point in that image back to real screen pixels, including the
monitor offset on multi-display setups.
"""

from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass

from PIL import Image


@dataclass
class Shot:
    image: Image.Image          # downscaled image the model sees
    left: int                   # monitor origin on the virtual desktop
    top: int
    scale: float                # real pixels per image pixel
    grid: bool = False          # draw a faint numbered grid on what the model sees

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        w, h = self.image.size
        x = min(max(x, 0), w - 1)
        y = min(max(y, 0), h - 1)
        return round(self.left + x * self.scale), round(self.top + y * self.scale)

    def model_image(self) -> Image.Image:
        """What the model sees: the screenshot, with a light numbered grid every 100 px
        when `grid` is on. The numbers let a model read coordinates instead of guessing."""
        image = self.image.convert("RGB")
        if not self.grid:
            return image
        from PIL import ImageDraw

        image = image.copy()
        draw = ImageDraw.Draw(image, "RGBA")
        w, h = image.size
        for x in range(100, w, 100):
            draw.line([(x, 0), (x, h)], fill=(255, 0, 200, 70), width=1)
            draw.text((x + 2, 2), str(x), fill=(255, 0, 200, 230))
        for y in range(100, h, 100):
            draw.line([(0, y), (w, y)], fill=(255, 0, 200, 70), width=1)
            draw.text((2, y + 2), str(y), fill=(255, 0, 200, 230))
        return image

    def jpeg_b64(self, quality: int = 70) -> str:
        buf = io.BytesIO()
        self.model_image().save(buf, "JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def fingerprint(self) -> str:
        small = self.image.convert("L").resize((64, 36))
        return hashlib.sha1(small.tobytes()).hexdigest()


def shrink(image: Image.Image, left: int = 0, top: int = 0, max_side: int = 1280) -> Shot:
    w, h = image.size
    scale = max(w, h) / max_side if max(w, h) > max_side else 1.0
    if scale > 1.0:
        image = image.resize((round(w / scale), round(h / scale)), Image.LANCZOS)
    return Shot(image=image, left=left, top=top, scale=scale)


def capture(monitor: int = 1, max_side: int = 1280) -> Shot:
    import mss

    with (mss.MSS() if hasattr(mss, "MSS") else mss.mss()) as sct:
        mon = sct.monitors[monitor]
        raw = sct.grab(mon)
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    return shrink(image, mon["left"], mon["top"], max_side)


def blank(width: int = 1280, height: int = 720) -> Shot:
    """A plain grey screen, for the offline demo and tests."""
    return Shot(image=Image.new("RGB", (width, height), (40, 40, 48)), left=0, top=0, scale=1.0)
