import pytest

from desktop_webrtc.common.protocol import (
    validate_control_event,
    validate_signaling_message,
)


def test_signaling_rejects_sender_impersonation_fields() -> None:
    message = {"type": "offer", "receiver": "peer-2", "payload": {"sdp": "v=0"}, "sender": "peer-1"}

    with pytest.raises(ValueError):
        validate_signaling_message(message)


@pytest.mark.parametrize(
    "event",
    [
        {"version": 1, "type": "mouse_move", "sequence": 1, "timestamp": 10, "x": -0.1, "y": 0.5},
        {
            "version": 1,
            "type": "mouse_move",
            "sequence": 1,
            "timestamp": 10,
            "x": 0.5,
            "y": float("nan"),
        },
        {"version": True, "type": "key_press", "sequence": 1, "timestamp": 10, "key": "x"},
        {"version": 1, "type": "key_press", "sequence": 1, "timestamp": 10, "key": "F13"},
        {"version": 1, "type": "shell", "sequence": 1, "timestamp": 10, "command": "no"},
    ],
)
def test_control_protocol_rejects_invalid_events(event: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        validate_control_event(event)


def test_control_protocol_normalizes_allowlisted_keys() -> None:
    event_type, data = validate_control_event(
        {"version": 1, "type": "key_press", "sequence": 3, "timestamp": 10, "key": "ArrowLeft"}
    )

    assert event_type == "key_press"
    assert data == {"key": "left"}

