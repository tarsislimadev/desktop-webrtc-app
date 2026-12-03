from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from fractions import Fraction

from aiortc import VideoStreamTrack
from av import VideoFrame
from PIL import Image

LOGGER = logging.getLogger(__name__)


class DesktopVideoTrack(VideoStreamTrack):
    def __init__(
        self,
        *,
        fps: int = 20,
        image_source: Callable[[], Image.Image] | None = None,
    ) -> None:
        super().__init__()
        if not 1 <= fps <= 60:
            raise ValueError("fps must be between 1 and 60")
        self.fps = fps
        self._image_source = image_source
        self._sct = None
        self._monitor: dict[str, int] | None = None
        self._frame_index = 0
        self._started_at = time.monotonic()
        self._closed = False

    def _capture(self) -> Image.Image:
        if self._image_source is not None:
            return self._image_source()
        if self._sct is None:
            import mss

            self._sct = mss.mss()
            if len(self._sct.monitors) < 2:
                self.stop()
                raise RuntimeError("no interactive primary display is available")
            self._monitor = self._sct.monitors[1]
        assert self._monitor is not None
        shot = self._sct.grab(self._monitor)
        return Image.frombytes("RGB", shot.size, shot.rgb)

    async def recv(self) -> VideoFrame:
        if self._closed:
            raise RuntimeError("screen capture track is closed")
        frame_started = time.monotonic()
        target_time = self._started_at + self._frame_index / self.fps
        delay = target_time - frame_started
        if delay > 0:
            await asyncio.sleep(delay)
        image = self._capture().convert("RGB")
        frame = VideoFrame.from_image(image)
        frame.pts = self._frame_index * 90_000 // self.fps
        frame.time_base = Fraction(1, 90_000)
        self._frame_index += 1
        latency_ms = (time.monotonic() - frame_started) * 1000
        LOGGER.debug(
            "captured frame width=%d height=%d latency_ms=%.1f",
            frame.width,
            frame.height,
            latency_ms,
        )
        return frame

    def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._sct is not None:
            self._sct.close()
            self._sct = None
        super().stop()

