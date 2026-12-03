import pytest

from desktop_webrtc.server.rooms import RoomRegistry


class FakeWebSocket:
    pass


@pytest.mark.asyncio
async def test_room_allows_one_peer_per_role_and_cleans_up() -> None:
    registry = RoomRegistry()
    host, existing = await registry.join("room", "host", FakeWebSocket())
    assert existing == []
    viewer, existing = await registry.join("room", "viewer", FakeWebSocket())
    assert existing == [host]
    assert await registry.target("room", host.peer_id) == host

    with pytest.raises(ValueError, match="already has a viewer"):
        await registry.join("room", "viewer", FakeWebSocket())

    assert await registry.leave("room", viewer.peer_id) == [host]
    assert await registry.leave("room", host.peer_id) == []
    assert await registry.room_count() == 0

