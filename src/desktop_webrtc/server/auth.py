from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

from desktop_webrtc.common.protocol import validate_room_id

ALLOWED_ROLES = {"host", "viewer"}
MAX_TOKEN_TTL_SECONDS = 3600


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_token(
    secret: str,
    room: str,
    role: str,
    *,
    ttl_seconds: int = 900,
    now: int | None = None,
) -> str:
    if len(secret.encode("utf-8")) < 32:
        raise ValueError("signing secret must contain at least 32 UTF-8 bytes")
    validate_room_id(room)
    if not isinstance(role, str) or role not in ALLOWED_ROLES:
        raise ValueError("role must be 'host' or 'viewer'")
    if (
        isinstance(ttl_seconds, bool)
        or not isinstance(ttl_seconds, int)
        or not 1 <= ttl_seconds <= MAX_TOKEN_TTL_SECONDS
    ):
        raise ValueError(f"token lifetime must be between 1 and {MAX_TOKEN_TTL_SECONDS} seconds")
    if now is not None and (isinstance(now, bool) or not isinstance(now, int)):
        raise ValueError("token issue time must be an integer")
    issued_at = int(time.time()) if now is None else now
    claims = {
        "version": 1,
        "room": room,
        "role": role,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
        "jti": secrets.token_urlsafe(18),
    }
    encoded = _b64encode(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode())
    signature = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64encode(signature)}"


def verify_token(
    token: str,
    secret: str,
    *,
    now: int | None = None,
    clock_skew_seconds: int = 30,
) -> dict[str, Any]:
    if len(secret.encode("utf-8")) < 32 or not isinstance(token, str) or len(token) > 4096:
        raise ValueError("invalid token")
    try:
        encoded, signature = token.split(".", 1)
        expected = hmac.new(
            secret.encode("utf-8"),
            encoded.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(expected, _b64decode(signature)):
            raise ValueError("invalid token signature")
        claims = json.loads(_b64decode(encoded))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid token") from exc
    if not isinstance(claims, dict) or set(claims) != {
        "version",
        "room",
        "role",
        "iat",
        "exp",
        "jti",
    }:
        raise ValueError("invalid token claims")
    current_time = int(time.time()) if now is None else now
    issued_at, expires_at = claims["iat"], claims["exp"]
    if (
        isinstance(claims["version"], bool)
        or claims["version"] != 1
        or not isinstance(claims["role"], str)
        or claims["role"] not in ALLOWED_ROLES
        or not isinstance(claims["jti"], str)
        or not claims["jti"]
        or isinstance(issued_at, bool)
        or not isinstance(issued_at, int)
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
        or issued_at > current_time + clock_skew_seconds
        or expires_at <= current_time
        or expires_at <= issued_at
        or expires_at - issued_at > MAX_TOKEN_TTL_SECONDS
    ):
        raise ValueError("token is expired or has invalid claims")
    validate_room_id(claims["room"])
    return claims


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a short-lived signaling room token.")
    parser.add_argument("--room", required=True, help="Room ID (letters, digits, '_' and '-')")
    parser.add_argument("--role", required=True, choices=sorted(ALLOWED_ROLES))
    parser.add_argument("--ttl", type=int, default=900, help="Lifetime in seconds (max 3600)")
    args = parser.parse_args()
    secret = os.getenv("SIGNALING_SECRET", "")
    print(issue_token(secret, args.room, args.role, ttl_seconds=args.ttl))


if __name__ == "__main__":
    main()

