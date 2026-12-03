from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable
from typing import Any, Protocol

from desktop_webrtc.common.protocol import (
    MAX_CONTROL_MESSAGE_BYTES,
    parse_json_object,
    validate_control_event,
)

LOGGER = logging.getLogger(__name__)


class Automation(Protocol):
    FAILSAFE: bool
    FailSafeException: type[Exception]

    def moveTo(self, x: int, y: int) -> None: ...  # noqa: N802

    def mouseDown(self, button: str) -> None: ...  # noqa: N802

    def mouseUp(self, button: str) -> None: ...  # noqa: N802

    def click(self, button: str, clicks: int) -> None: ...

    def scroll(self, amount: int) -> None: ...

    def hscroll(self, amount: int) -> None: ...

    def keyDown(self, key: str) -> None: ...  # noqa: N802

    def keyUp(self, key: str) -> None: ...  # noqa: N802

    def press(self, key: str) -> None: ...

    def size(self) -> tuple[int, int]: ...


class ControlInput:
    def __init__(
        self,
        automation: Automation,
        *,
        max_events_per_second: int = 60,
        on_state_change: Callable[[bool], None] | None = None,
        fail_safe_exception: type[Exception] | None = None,
    ) -> None:
        self._automation = automation
        self._automation.FAILSAFE = True
        self._enabled = False
        self._last_sequence = 0
        self._event_times: deque[float] = deque()
        self._max_events_per_second = max_events_per_second
        self._fail_safe_exception = fail_safe_exception
        self._held_keys: set[str] = set()
        self._held_buttons: set[str] = set()
        self._state_listeners: list[Callable[[bool], None]] = []
        if on_state_change is not None:
            self._state_listeners.append(on_state_change)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        if self._enabled == enabled:
            if not enabled:
                self._release_all()
            return
        self._enabled = enabled
        try:
            if not enabled:
                self._release_all()
        finally:
            LOGGER.info("remote control enabled=%s", enabled)
            for listener in tuple(self._state_listeners):
                listener(enabled)

    def add_state_listener(self, listener: Callable[[bool], None]) -> None:
        self._state_listeners.append(listener)

    def remove_state_listener(self, listener: Callable[[bool], None]) -> None:
        self._state_listeners.remove(listener)

    def reset_session(self) -> None:
        self.set_enabled(False)
        self._last_sequence = 0
        self._event_times.clear()

    def handle_raw(self, raw: str) -> None:
        event = parse_json_object(raw, max_bytes=MAX_CONTROL_MESSAGE_BYTES)
        event_type, data = validate_control_event(event)
        sequence = event["sequence"]
        now = time.time()
        event_time = event["timestamp"] / 1000
        if sequence <= self._last_sequence:
            raise ValueError("control event sequence is stale or out of order")
        if event_time < now - 10 or event_time > now + 5:
            raise ValueError("control event timestamp is stale or too far in the future")
        monotonic_now = time.monotonic()
        while self._event_times and monotonic_now - self._event_times[0] >= 1:
            self._event_times.popleft()
        if len(self._event_times) >= self._max_events_per_second:
            raise ValueError("control event rate limit exceeded")
        self._event_times.append(monotonic_now)
        self._last_sequence = sequence
        if not self._enabled:
            return
        try:
            self._execute(event_type, data)
        except Exception as exc:
            if self._fail_safe_exception is not None and isinstance(
                exc,
                self._fail_safe_exception,
            ):
                self.set_enabled(False)
            raise

    def _execute(self, event_type: str, data: dict[str, Any]) -> None:
        if event_type == "mouse_move":
            width, height = self._automation.size()
            if width < 1 or height < 1:
                raise RuntimeError("primary display dimensions are unavailable")
            x = round(data["x"] * max(0, width - 1))
            y = round(data["y"] * max(0, height - 1))
            self._automation.moveTo(x, y)
        elif event_type == "mouse_down":
            self._automation.mouseDown(button=data["button"])
            self._held_buttons.add(data["button"])
        elif event_type == "mouse_up":
            self._automation.mouseUp(button=data["button"])
            self._held_buttons.discard(data["button"])
        elif event_type == "mouse_click":
            self._automation.click(button=data["button"], clicks=data.get("clicks", 1))
        elif event_type == "mouse_scroll":
            if data["deltaY"]:
                self._automation.scroll(data["deltaY"])
            if data["deltaX"]:
                self._automation.hscroll(data["deltaX"])
        elif event_type == "key_down":
            key = data["key"]
            if key not in self._held_keys:
                self._automation.keyDown(key)
                self._held_keys.add(key)
        elif event_type == "key_up":
            key = data["key"]
            if key in self._held_keys:
                self._automation.keyUp(key)
                self._held_keys.discard(key)
        elif event_type == "key_press":
            self._automation.press(data["key"])

    def _release_all(self) -> None:
        for key in tuple(self._held_keys):
            self._automation.keyUp(key)
            self._held_keys.discard(key)
        for button in tuple(self._held_buttons):
            self._automation.mouseUp(button=button)
            self._held_buttons.discard(button)

