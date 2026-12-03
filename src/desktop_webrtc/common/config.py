from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    signaling_secret: str = ""
    log_level: str = "INFO"
    ice_servers: tuple[dict[str, Any], ...] = ()
    allowed_origins: tuple[str, ...] = (
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    )
    fps: int = 20
    max_control_events_per_second: int = 60

    @classmethod
    def from_env(cls, *, require_signing_secret: bool = True) -> Settings:
        ice_servers_raw = os.getenv("ICE_SERVERS", "[]")
        try:
            ice_servers = json.loads(ice_servers_raw)
        except json.JSONDecodeError as exc:
            raise ValueError("ICE_SERVERS must contain a JSON array") from exc
        if not isinstance(ice_servers, list) or not all(
            isinstance(server, dict) for server in ice_servers
        ):
            raise ValueError("ICE_SERVERS must be a JSON array of ICE server objects")

        origins = tuple(
            origin.strip()
            for origin in os.getenv(
                "WEB_ALLOWED_ORIGINS",
                "http://localhost:8000,http://127.0.0.1:8000",
            ).split(",")
            if origin.strip()
        )
        try:
            settings = cls(
                host=os.getenv("SERVER_HOST", "127.0.0.1"),
                port=int(os.getenv("SERVER_PORT", "8000")),
                signaling_secret=os.getenv("SIGNALING_SECRET", ""),
                log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
                ice_servers=tuple(ice_servers),
                allowed_origins=origins,
                fps=int(os.getenv("HOST_FPS", "20")),
                max_control_events_per_second=int(os.getenv("MAX_CONTROL_EVENTS_PER_SECOND", "60")),
            )
        except ValueError as exc:
            raise ValueError("Invalid integer in environment configuration") from exc
        settings.validate(require_signing_secret=require_signing_secret)
        return settings

    def validate(self, *, require_signing_secret: bool = True) -> None:
        if self.port < 1 or self.port > 65535:
            raise ValueError("SERVER_PORT must be between 1 and 65535")
        if self.fps < 1 or self.fps > 60:
            raise ValueError("HOST_FPS must be between 1 and 60")
        if not 1 <= self.max_control_events_per_second <= 1000:
            raise ValueError("MAX_CONTROL_EVENTS_PER_SECOND must be between 1 and 1000")
        if require_signing_secret and len(self.signaling_secret.encode("utf-8")) < 32:
            raise ValueError("SIGNALING_SECRET must contain at least 32 UTF-8 bytes")
        for server in self.ice_servers:
            urls = server.get("urls")
            if (
                not isinstance(urls, str | list)
                or not urls
                or (
                    isinstance(urls, list)
                    and not all(isinstance(url, str) and url for url in urls)
                )
                or (isinstance(urls, str) and not urls)
            ):
                raise ValueError("Each ICE server must have a non-empty 'urls' value")

