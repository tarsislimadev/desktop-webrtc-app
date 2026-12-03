from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from urllib.parse import urlparse

from desktop_webrtc.common.config import Settings
from desktop_webrtc.host.input import Automation, ControlInput
from desktop_webrtc.host.signaling import HostSignalingClient, SignalingAuthenticationError

LOGGER = logging.getLogger("desktop_webrtc.host")


async def _read_console_command() -> str:
    import msvcrt

    characters: list[str] = []
    while True:
        if msvcrt.kbhit():
            character = msvcrt.getwch()
            if character in {"\x00", "\xe0"}:
                msvcrt.getwch()
            elif character == "\r":
                print(flush=True)
                return "".join(characters)
            elif character == "\x03":
                return "quit"
            elif character == "\b":
                if characters:
                    characters.pop()
                    print("\b \b", end="", flush=True)
            else:
                characters.append(character)
                print(character, end="", flush=True)
        await asyncio.sleep(0.05)


def _enable_per_monitor_dpi_awareness() -> None:
    import ctypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    set_awareness = user32.SetProcessDpiAwarenessContext
    set_awareness.argtypes = [ctypes.c_void_p]
    set_awareness.restype = ctypes.c_bool
    if set_awareness(ctypes.c_void_p(-4)):
        return

    get_context = user32.GetThreadDpiAwarenessContext
    get_context.restype = ctypes.c_void_p
    get_awareness = user32.GetAwarenessFromDpiAwarenessContext
    get_awareness.argtypes = [ctypes.c_void_p]
    get_awareness.restype = ctypes.c_int
    if get_awareness(get_context()) != 2:
        raise ctypes.WinError(ctypes.get_last_error())


async def _console(control: ControlInput) -> None:
    print(
        "Host ready. Remote control is OFF. Commands: enable, disable, status, quit.",
        flush=True,
    )
    while True:
        print("host> ", end="", flush=True)
        command = (await _read_console_command()).strip().lower()
        if command == "enable":
            control.set_enabled(True)
        elif command == "disable":
            control.set_enabled(False)
        elif command == "status":
            print(f"Remote control: {'ON' if control.enabled else 'OFF'}", flush=True)
        elif command in {"quit", "exit"}:
            return
        elif command:
            print("Unknown command. Use enable, disable, status, or quit.", flush=True)


def _validate_server_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"ws", "wss"} or not parsed.netloc or parsed.path not in {"", "/"}:
        raise ValueError("SERVER_URL must be a ws:// or wss:// origin without a path")
    return value.rstrip("/") + "/ws"


async def _run(server_url: str, token: str, settings: Settings, automation: Automation) -> None:
    control = ControlInput(
        automation,
        max_events_per_second=settings.max_control_events_per_second,
        fail_safe_exception=automation.FailSafeException,
    )
    signaling = HostSignalingClient(settings, server_url, token, control)
    tasks = {
        asyncio.create_task(signaling.run()),
        asyncio.create_task(_console(control)),
    }
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            exception = task.exception() if not task.cancelled() else None
            if exception is not None:
                raise exception
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        control.set_enabled(False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Windows desktop streaming host.")
    parser.add_argument("--server", default=os.getenv("SERVER_URL", "ws://127.0.0.1:8000"))
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("the desktop host is supported on Windows 10/11 only")
    if not sys.stdin.isatty():
        parser.error("run the host in an interactive desktop terminal for consent controls")
    token = os.getenv("HOST_TOKEN", "")
    if not token:
        parser.error("set HOST_TOKEN to a short-lived host room token")
    try:
        server_url = _validate_server_url(args.server)
        settings = Settings.from_env(require_signing_secret=False)
    except ValueError as exc:
        parser.error(str(exc))

    _enable_per_monitor_dpi_awareness()
    import pyautogui

    pyautogui.PAUSE = 0.01
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        asyncio.run(_run(server_url, token, settings, pyautogui))
    except SignalingAuthenticationError as exc:
        LOGGER.error("host authentication failed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()

