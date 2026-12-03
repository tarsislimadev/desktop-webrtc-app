from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field

from fastapi import WebSocket


@dataclass
class Peer:
    peer_id: str
    role: str
    websocket: WebSocket


@dataclass
class Room:
    peers: dict[str, Peer] = field(default_factory=dict)


class RoomRegistry:
    def __init__(self) -> None:
        self._rooms: dict[str, Room] = {}
        self._lock = asyncio.Lock()

    async def join(self, room_id: str, role: str, websocket: WebSocket) -> tuple[Peer, list[Peer]]:
        async with self._lock:
            room = self._rooms.setdefault(room_id, Room())
            if any(peer.role == role for peer in room.peers.values()):
                if not room.peers:
                    self._rooms.pop(room_id, None)
                raise ValueError(f"room already has a {role}")
            peer = Peer(peer_id=secrets.token_urlsafe(18), role=role, websocket=websocket)
            existing = list(room.peers.values())
            room.peers[peer.peer_id] = peer
            return peer, existing

    async def target(self, room_id: str, peer_id: str) -> Peer | None:
        async with self._lock:
            room = self._rooms.get(room_id)
            return room.peers.get(peer_id) if room else None

    async def leave(self, room_id: str, peer_id: str) -> list[Peer]:
        async with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return []
            room.peers.pop(peer_id, None)
            remaining = list(room.peers.values())
            if not remaining:
                self._rooms.pop(room_id, None)
            return remaining

    async def room_count(self) -> int:
        async with self._lock:
            return len(self._rooms)

