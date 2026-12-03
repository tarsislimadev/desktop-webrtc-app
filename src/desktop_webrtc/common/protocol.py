from __future__ import annotations

import json
import math
import re
from typing import Any

ROOM_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_SIGNALING_MESSAGE_BYTES = 1_000_000
MAX_CONTROL_MESSAGE_BYTES = 4096
MAX_SDP_BYTES = 900_000
MAX_ICE_CANDIDATE_BYTES = 4096

SIGNAL_TYPES = {"offer", "answer", "ice-candidate"}
CONTROL_TYPES = {
    "mouse_move",
    "mouse_down",
    "mouse_up",
    "mouse_click",
    "mouse_scroll",
    "key_down",
    "key_up",
    "key_press",
}
MOUSE_BUTTONS = {"left", "middle", "right"}
KEY_NAMES = {
    "Backspace": "backspace",
    "Tab": "tab",
    "Enter": "enter",
    "Escape": "esc",
    " ": "space",
    "ArrowLeft": "left",
    "ArrowUp": "up",
    "ArrowRight": "right",
    "ArrowDown": "down",
    "Delete": "delete",
    "Home": "home",
    "End": "end",
    "PageUp": "pageup",
    "PageDown": "pagedown",
    "Insert": "insert",
    "Shift": "shift",
    "Control": "ctrl",
    "Alt": "alt",
    "Meta": "win",
    "CapsLock": "capslock",
    **{f"F{number}": f"f{number}" for number in range(1, 13)},
}


def _utf8_size(value: str) -> int:
    try:
        return len(value.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValueError("string contains invalid Unicode") from exc


def parse_json_object(raw: str, *, max_bytes: int) -> dict[str, Any]:
    if _utf8_size(raw) > max_bytes:
        raise ValueError("message exceeds the permitted size")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("message must be valid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("message must be a JSON object")
    return value


def validate_room_id(room: Any) -> str:
    if not isinstance(room, str) or ROOM_PATTERN.fullmatch(room) is None:
        raise ValueError("room must contain 1-64 letters, digits, '_' or '-'")
    return room


def validate_signaling_message(message: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    if set(message) != {"type", "receiver", "payload"}:
        raise ValueError("signaling message has unexpected fields")
    message_type = message.get("type")
    receiver = message.get("receiver")
    payload = message.get("payload")
    if not isinstance(message_type, str) or message_type not in SIGNAL_TYPES:
        raise ValueError("unsupported signaling message type")
    if not isinstance(receiver, str) or not 1 <= len(receiver) <= 64:
        raise ValueError("receiver must be a peer ID")
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")

    if message_type in {"offer", "answer"}:
        if set(payload) != {"sdp"} or not isinstance(payload["sdp"], str):
            raise ValueError("SDP payload must contain only a string 'sdp'")
        if not payload["sdp"] or _utf8_size(payload["sdp"]) > MAX_SDP_BYTES:
            raise ValueError("SDP is empty or exceeds the permitted size")
    else:
        if set(payload) != {"candidate", "sdpMid", "sdpMLineIndex"}:
            raise ValueError("ICE payload has an invalid shape")
        candidate, mid, line_index = (
            payload["candidate"],
            payload["sdpMid"],
            payload["sdpMLineIndex"],
        )
        if (
            not isinstance(candidate, str)
            or _utf8_size(candidate) > MAX_ICE_CANDIDATE_BYTES
        ):
            raise ValueError("ICE candidate is invalid or too large")
        if mid is not None and (not isinstance(mid, str) or len(mid) > 256):
            raise ValueError("sdpMid must be a short string or null")
        if line_index is not None and (
            isinstance(line_index, bool) or not isinstance(line_index, int) or line_index < 0
        ):
            raise ValueError("sdpMLineIndex must be a non-negative integer or null")
    return message_type, receiver, payload


def validate_control_event(event: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    event_type = event.get("type")
    version = event.get("version")
    if (
        isinstance(version, bool)
        or version != 1
        or not isinstance(event_type, str)
        or event_type not in CONTROL_TYPES
    ):
        raise ValueError("unsupported control protocol version or event type")

    sequence = event.get("sequence")
    timestamp = event.get("timestamp")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise ValueError("sequence must be a positive integer")
    if isinstance(timestamp, bool) or not isinstance(timestamp, int | float):
        raise ValueError("timestamp must be a number")
    if not math.isfinite(timestamp):
        raise ValueError("timestamp must be finite")

    data = {
        key: value
        for key, value in event.items()
        if key not in {"type", "version", "sequence", "timestamp"}
    }
    if event_type == "mouse_move":
        if set(data) != {"x", "y"}:
            raise ValueError("mouse_move requires x and y only")
        for coordinate in data.values():
            if (
                isinstance(coordinate, bool)
                or not isinstance(coordinate, int | float)
                or not math.isfinite(coordinate)
                or coordinate < 0
                or coordinate > 1
            ):
                raise ValueError("mouse coordinates must be finite values between 0 and 1")
    elif event_type in {"mouse_down", "mouse_up", "mouse_click"}:
        required = (
            {"button", "clicks"}
            if event_type == "mouse_click" and "clicks" in data
            else {"button"}
        )
        if (
            set(data) != required
            or not isinstance(data.get("button"), str)
            or data["button"] not in MOUSE_BUTTONS
        ):
            raise ValueError("mouse button event contains invalid fields or button")
        if "clicks" in data and (
            isinstance(data["clicks"], bool)
            or not isinstance(data["clicks"], int)
            or not 1 <= data["clicks"] <= 3
        ):
            raise ValueError("clicks must be an integer from 1 to 3")
    elif event_type == "mouse_scroll":
        if set(data) != {"deltaX", "deltaY"}:
            raise ValueError("mouse_scroll requires deltaX and deltaY only")
        for delta in data.values():
            if isinstance(delta, bool) or not isinstance(delta, int) or abs(delta) > 1000:
                raise ValueError("scroll deltas must be integers between -1000 and 1000")
    elif event_type in {"key_down", "key_up", "key_press"}:
        if set(data) != {"key"} or not isinstance(data["key"], str):
            raise ValueError("key event requires a string key")
        key = data["key"]
        if key not in KEY_NAMES and not (
            len(key) == 1 and key.isascii() and key.isalnum()
        ):
            raise ValueError("key is not in the supported key allowlist")
        data["key"] = KEY_NAMES.get(key, key.lower())
    return event_type, data

