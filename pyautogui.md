# Python PyAutoGUI

PyAutoGUI is a cross-platform Python module for programmatically controlling the mouse and keyboard to automate GUI interactions on Windows, macOS, and Linux.

Install:
```bash
pip install pyautogui
```
On Linux, also run `sudo apt-get install python3-tk python3-dev scrot` for screenshot support.

Basic usage:
```python
import pyautogui

pyautogui.moveTo(100, 150)        # move mouse to coordinates
pyautogui.click()                  # click at current position
pyautogui.click(200, 220)         # click at specific coords
pyautogui.typewrite('Hello!', interval=0.1)
pyautogui.hotkey('ctrl', 'c')     # copy
pyautogui.screenshot()            # capture screen (returns PIL Image)
pyautogui.locateOnScreen('btn.png')  # find image on screen
```

Key features:
- Mouse: `moveTo`, `moveRel`, `click`, `doubleClick`, `dragTo`, `scroll`
- Keyboard: `typewrite`, `press`, `hotkey`, `keyDown`/`keyUp`
- Screenshots & image recognition (finds a button/icon on screen)
- Alert/confirm/prompt message boxes
- Fail-safe: moving the mouse to a screen corner raises `FailSafeException` (disable with `pyautogui.FAILSAFE = False`)
- `pyautogui.PAUSE` (default 0.1s) adds a delay after every call

Limitations: works only on the primary monitor, requires a graphical display (no headless/CLI), and does not support mobile platforms.

