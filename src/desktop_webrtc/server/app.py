from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from desktop_webrtc.common.config import Settings
from desktop_webrtc.common.protocol import (
    MAX_SIGNALING_MESSAGE_BYTES,
    parse_json_object,
    validate_signaling_message,
)
from desktop_webrtc.server.auth import verify_token
from desktop_webrtc.server.rooms import Peer, RoomRegistry

LOGGER = logging.getLogger("desktop_webrtc.signaling")
WEB_DIR = Path(__file__).resolve().parents[1] / "web"


class MessageRateLimit:
    def __init__(self, limit: int, window_seconds: float = 1.0) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._timestamps: deque[float] = deque()

    def allow(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        while self._timestamps and current - self._timestamps[0] >= self.window_seconds:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.limit:
            return False
        self._timestamps.append(current)
        return True


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.from_env()
    config.validate()
    registry = RoomRegistry()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=getattr(logging, config.log_level, logging.INFO),
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
        yield

    app = FastAPI(title="Desktop WebRTC signaling", lifespan=lifespan)
    app.state.settings = config
    app.state.rooms = registry

    @app.middleware("http")
    async def security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self' ws: wss:; "
            "img-src 'self' data: blob:; media-src 'self' blob:; "
            "style-src 'self'; script-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    async def viewer() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/app.js")
    async def viewer_script() -> FileResponse:
        return FileResponse(WEB_DIR / "app.js", media_type="text/javascript")

    @app.get("/styles.css")
    async def viewer_styles() -> FileResponse:
        return FileResponse(WEB_DIR / "styles.css", media_type="text/css")

    @app.websocket("/ws")
    async def signaling(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin")
        if origin and origin not in config.allowed_origins:
            await websocket.close(code=4403, reason="origin not allowed")
            return

        await websocket.accept()
        peer: Peer | None = None
        room_id: str | None = None
        try:
            raw_join = await asyncio.wait_for(websocket.receive_text(), timeout=10)
            if len(raw_join.encode("utf-8")) > 8192:
                raise ValueError("join message is too large")
            join_message = parse_json_object(raw_join, max_bytes=8192)
            if set(join_message) != {"type", "token"} or join_message.get("type") != "join":
                raise ValueError("first message must be a join with a room token")
            claims = verify_token(join_message["token"], config.signaling_secret)
            room_id = claims["room"]
            peer, existing_peers = await registry.join(room_id, claims["role"], websocket)
            await websocket.send_json(
                {
                    "type": "joined",
                    "peer_id": peer.peer_id,
                    "role": peer.role,
                    "peers": [
                        {"peer_id": item.peer_id, "role": item.role}
                        for item in existing_peers
                    ],
                    "ice_servers": list(config.ice_servers),
                }
            )
            for existing in existing_peers:
                await existing.websocket.send_json(
                    {"type": "peer_joined", "peer_id": peer.peer_id, "role": peer.role}
                )
            LOGGER.info("peer joined room=%s role=%s peer=%s", room_id, peer.role, peer.peer_id)
            limiter = MessageRateLimit(limit=120)

            while True:
                raw_message = await websocket.receive_text()
                if not limiter.allow():
                    await websocket.send_json(
                        {"type": "error", "message": "signaling rate limit exceeded"}
                    )
                    continue
                message = parse_json_object(raw_message, max_bytes=MAX_SIGNALING_MESSAGE_BYTES)
                message_type, receiver_id, payload = validate_signaling_message(message)
                target = await registry.target(room_id, receiver_id)
                if target is None or target.role == peer.role:
                    raise ValueError("receiver is not an authorized peer in this room")
                await target.websocket.send_json(
                    {
                        "type": message_type,
                        "room": room_id,
                        "sender": peer.peer_id,
                        "receiver": target.peer_id,
                        "payload": payload,
                    }
                )
        except WebSocketDisconnect:
            pass
        except TimeoutError:
            await websocket.close(code=4408, reason="join timed out")
        except ValueError as exc:
            LOGGER.warning("signaling rejected: %s", exc)
            try:
                await websocket.send_json({"type": "error", "message": str(exc)})
                await websocket.close(code=4400, reason="invalid signaling message")
            except RuntimeError:
                pass
        finally:
            if peer is not None and room_id is not None:
                remaining = await registry.leave(room_id, peer.peer_id)
                LOGGER.info("peer left room=%s role=%s peer=%s", room_id, peer.role, peer.peer_id)
                for other in remaining:
                    try:
                        await other.websocket.send_json(
                            {"type": "peer_left", "peer_id": peer.peer_id, "role": peer.role}
                        )
                    except (RuntimeError, WebSocketDisconnect):
                        continue

    return app


def main() -> None:
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()

