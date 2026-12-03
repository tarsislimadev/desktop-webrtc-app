from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets
from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.sdp import candidate_from_sdp

from desktop_webrtc.common.config import Settings
from desktop_webrtc.host.capture import DesktopVideoTrack
from desktop_webrtc.host.input import ControlInput

LOGGER = logging.getLogger(__name__)


class SignalingAuthenticationError(RuntimeError):
    pass


class HostPeer:
    def __init__(
        self,
        *,
        host_id: str,
        viewer_id: str,
        settings: Settings,
        control: ControlInput,
    ) -> None:
        from aiortc import RTCConfiguration, RTCIceServer

        servers = [
            RTCIceServer(
                urls=server["urls"],
                username=server.get("username"),
                credential=server.get("credential"),
            )
            for server in settings.ice_servers
        ]
        self.host_id = host_id
        self.viewer_id = viewer_id
        self.pc = RTCPeerConnection(RTCConfiguration(iceServers=servers))
        self.control = control
        self._pending_candidates: list[dict[str, Any]] = []
        self._candidate_count = 0
        self._closed = False
        self.pc.addTrack(DesktopVideoTrack(fps=settings.fps))
        self.pc.on("datachannel", self._on_datachannel)
        self.pc.on("connectionstatechange", self._on_connection_state)

    def _on_datachannel(self, channel: Any) -> None:
        if channel.label != "control":
            channel.close()
            return

        @channel.on("open")
        def on_open() -> None:
            channel.send(json.dumps({"type": "control_status", "enabled": self.control.enabled}))

        @channel.on("message")
        def on_message(message: str | bytes) -> None:
            if not isinstance(message, str):
                LOGGER.warning("binary control message rejected peer=%s", self.viewer_id)
                return
            try:
                self.control.handle_raw(message)
            except ValueError as exc:
                LOGGER.warning("control event rejected peer=%s: %s", self.viewer_id, exc)

        def broadcast_control_state(enabled: bool) -> None:
            if channel.readyState == "open":
                channel.send(json.dumps({"type": "control_status", "enabled": enabled}))

        self.control.add_state_listener(broadcast_control_state)

        @channel.on("close")
        def on_close() -> None:
            try:
                self.control.set_enabled(False)
            finally:
                self.control.remove_state_listener(broadcast_control_state)

    def _on_connection_state(self) -> None:
        LOGGER.info(
            "WebRTC connection state peer=%s state=%s",
            self.viewer_id,
            self.pc.connectionState,
        )

    async def handle_offer(self, sdp: str) -> None:
        if self.pc.remoteDescription is not None:
            raise ValueError("a second SDP offer is not supported")
        await self.pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="offer"))
        for candidate in self._pending_candidates:
            await self._add_candidate(candidate)
        self._pending_candidates.clear()
        await self.pc.setLocalDescription(await self.pc.createAnswer())

    async def handle_candidate(self, payload: dict[str, Any]) -> None:
        self._candidate_count += 1
        if self._candidate_count > 128:
            raise ValueError("too many ICE candidates in one peer session")
        if self.pc.remoteDescription is None:
            if len(self._pending_candidates) >= 64:
                raise ValueError("too many ICE candidates before the SDP offer")
            self._pending_candidates.append(payload)
        else:
            await self._add_candidate(payload)

    async def _add_candidate(self, payload: dict[str, Any]) -> None:
        candidate_text = payload["candidate"]
        if not candidate_text:
            await self.pc.addIceCandidate(None)
            return
        prefix = "candidate:"
        if not candidate_text.startswith(prefix):
            raise ValueError("invalid ICE candidate prefix")
        candidate = candidate_from_sdp(candidate_text[len(prefix) :])
        candidate.sdpMid = payload["sdpMid"]
        candidate.sdpMLineIndex = payload["sdpMLineIndex"]
        await self.pc.addIceCandidate(candidate)

    async def answer_payload(self) -> dict[str, str]:
        if self.pc.localDescription is None:
            raise RuntimeError("local SDP answer has not been generated")
        return {"sdp": self.pc.localDescription.sdp}

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.control.set_enabled(False)
        await self.pc.close()


class HostSignalingClient:
    def __init__(
        self,
        settings: Settings,
        server_url: str,
        token: str,
        control: ControlInput,
    ) -> None:
        self.settings = settings
        self.server_url = server_url
        self.token = token
        self.control = control
        self._peer: HostPeer | None = None
        self._ws: Any = None
        self._host_id: str | None = None

    async def run(self) -> None:
        delay = 1
        while True:
            try:
                async with websockets.connect(
                    self.server_url,
                    max_size=1_000_000,
                    ping_interval=20,
                    ping_timeout=20,
                ) as websocket:
                    self._ws = websocket
                    await websocket.send(json.dumps({"type": "join", "token": self.token}))
                    first = json.loads(await asyncio.wait_for(websocket.recv(), timeout=10))
                    if first.get("type") == "error":
                        raise SignalingAuthenticationError(
                            first.get("message", "signaling rejected token")
                        )
                    if first.get("type") != "joined" or first.get("role") != "host":
                        raise SignalingAuthenticationError(
                            "signaling server did not authorize this host"
                        )
                    self._host_id = first["peer_id"]
                    LOGGER.info("host joined signaling room peer=%s", first["peer_id"])
                    delay = 1
                    for peer in first["peers"]:
                        if peer["role"] == "viewer":
                            await self._viewer_joined(peer["peer_id"])
                    async for raw in websocket:
                        try:
                            message = json.loads(raw)
                            if not isinstance(message, dict):
                                raise ValueError("signaling message must be an object")
                            await self._handle(message)
                        except (KeyError, TypeError, ValueError) as exc:
                            LOGGER.warning("invalid peer signaling message ignored: %s", exc)
                    LOGGER.warning("signaling socket closed; retrying in %ds", delay)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 30)
            except SignalingAuthenticationError:
                raise
            except (TimeoutError, OSError, websockets.WebSocketException) as exc:
                LOGGER.warning("signaling connection lost: %s; retrying in %ds", exc, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
            finally:
                self._ws = None
                if self._peer is not None:
                    await self._peer.close()
                    self._peer = None

    async def _viewer_joined(self, viewer_id: str) -> None:
        if self._peer is not None:
            await self._peer.close()
        self.control.reset_session()
        if self._host_id is None:
            raise RuntimeError("host must join signaling before a viewer can connect")
        self._peer = HostPeer(
            host_id=self._host_id,
            viewer_id=viewer_id,
            settings=self.settings,
            control=self.control,
        )
        LOGGER.info("viewer connected peer=%s; waiting for browser offer", viewer_id)

    async def _handle(self, message: dict[str, Any]) -> None:
        message_type = message.get("type")
        if message_type == "peer_joined" and message.get("role") == "viewer":
            await self._viewer_joined(message["peer_id"])
            return
        if (
            message_type == "peer_left"
            and self._peer
            and message.get("peer_id") == self._peer.viewer_id
        ):
            await self._peer.close()
            self._peer = None
            return
        if message_type not in {"offer", "ice-candidate"} or self._peer is None:
            return
        if (
            message.get("sender") != self._peer.viewer_id
            or message.get("receiver") != self._peer.host_id
        ):
            raise ValueError("signaling peer identity does not match the authorized session")
        if message_type == "offer":
            await self._peer.handle_offer(message["payload"]["sdp"])
            await self._send(
                {
                    "type": "answer",
                    "receiver": self._peer.viewer_id,
                    "payload": await self._peer.answer_payload(),
                }
            )
        else:
            await self._peer.handle_candidate(message["payload"])

    async def _send(self, message: dict[str, Any]) -> None:
        if self._ws is None:
            raise ConnectionError("signaling socket is closed")
        await self._ws.send(json.dumps(message))

