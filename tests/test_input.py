import json
import time

import pytest

from desktop_webrtc.host.input import ControlInput


class FakeAutomation:
    FAILSAFE = False

    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def size(self) -> tuple[int, int]:
        return 1920, 1080

    def moveTo(self, x: int, y: int) -> None:  # noqa: N802
        self.calls.append(("move", x, y))

    def mouseDown(self, button: str) -> None:  # noqa: N802
        self.calls.append(("down", button))

    def mouseUp(self, button: str) -> None:  # noqa: N802
        self.calls.append(("up", button))

    def click(self, button: str, clicks: int) -> None:
        self.calls.append(("click", button, clicks))

    def scroll(self, amount: int) -> None:
        self.calls.append(("scroll", amount))

    def hscroll(self, amount: int) -> None:
        self.calls.append(("hscroll", amount))

    def keyDown(self, key: str) -> None:  # noqa: N802
        self.calls.append(("key_down", key))

    def keyUp(self, key: str) -> None:  # noqa: N802
        self.calls.append(("key_up", key))

    def press(self, key: str) -> None:
        self.calls.append(("press", key))


def control_message(sequence: int, event_type: str, **data: object) -> str:
    return json.dumps(
        {
            "version": 1,
            "type": event_type,
            "sequence": sequence,
            "timestamp": time.time() * 1000,
            **data,
        }
    )


def test_control_starts_disabled_and_maps_coordinates() -> None:
    automation = FakeAutomation()
    control = ControlInput(automation)
    control.handle_raw(control_message(1, "mouse_move", x=1, y=0))
    assert automation.calls == []

    control.set_enabled(True)
    control.handle_raw(control_message(2, "mouse_move", x=1, y=0))

    assert automation.FAILSAFE is True
    assert automation.calls == [("move", 1919, 0)]


def test_disabling_control_releases_held_keys_and_buttons() -> None:
    automation = FakeAutomation()
    control = ControlInput(automation)
    control.set_enabled(True)
    control.handle_raw(control_message(1, "key_down", key="Shift"))
    control.handle_raw(control_message(2, "mouse_down", button="left"))
    control.set_enabled(False)

    assert automation.calls == [
        ("key_down", "shift"),
        ("down", "left"),
        ("key_up", "shift"),
        ("up", "left"),
    ]


def test_stale_sequence_and_timestamp_are_rejected() -> None:
    automation = FakeAutomation()
    control = ControlInput(automation)
    control.set_enabled(True)
    control.handle_raw(control_message(2, "key_press", key="a"))
    with pytest.raises(ValueError, match="sequence"):
        control.handle_raw(control_message(2, "key_press", key="b"))
    stale = json.dumps(
        {
            "version": 1,
            "type": "key_press",
            "sequence": 3,
            "timestamp": (time.time() - 11) * 1000,
            "key": "c",
        }
    )
    with pytest.raises(ValueError, match="timestamp"):
        control.handle_raw(stale)
    assert automation.calls == [("press", "a")]


def test_new_session_resets_sequence_after_disabling_control() -> None:
    automation = FakeAutomation()
    control = ControlInput(automation)
    control.handle_raw(control_message(25, "key_press", key="a"))
    control.reset_session()
    control.set_enabled(True)

    control.handle_raw(control_message(1, "key_press", key="b"))

    assert automation.calls == [("press", "b")]


def test_pyautogui_failsafe_disables_remote_control() -> None:
    class FailSafeError(Exception):
        pass

    class FailSafeAutomation(FakeAutomation):
        def moveTo(self, x: int, y: int) -> None:  # noqa: N802
            raise FailSafeError

    states: list[bool] = []
    control = ControlInput(
        FailSafeAutomation(),
        on_state_change=states.append,
        fail_safe_exception=FailSafeError,
    )
    control.set_enabled(True)

    with pytest.raises(FailSafeError):
        control.handle_raw(control_message(1, "mouse_move", x=0, y=0))

    assert not control.enabled
    assert states == [True, False]

