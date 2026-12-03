import pytest
from PIL import Image

from desktop_webrtc.host.capture import DesktopVideoTrack


@pytest.mark.asyncio
async def test_capture_track_converts_synthetic_image_to_video_frame() -> None:
    track = DesktopVideoTrack(fps=30, image_source=lambda: Image.new("RGB", (16, 8), "red"))

    first = await track.recv()
    second = await track.recv()

    assert (first.width, first.height) == (16, 8)
    assert first.pts == 0
    assert second.pts > first.pts
    track.stop()

