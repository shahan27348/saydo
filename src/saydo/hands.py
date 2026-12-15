"""Hands: turn actions into real mouse and keyboard input.

`DryHands` prints what would happen and touches nothing (the default).
`LiveHands` uses pyautogui (`pip install "saydo[live]"`). pyautogui's
fail-safe stays on: slam the mouse into a screen corner to stop instantly.
`StopSwitch` adds a second brake: press Esc twice to stop.
"""

from __future__ import annotations

import time
from typing import Callable

from saydo.actions import Action
from saydo.screen import Shot


class Stopped(Exception):
    """The user pulled the brake."""


class DryHands:
    live = False

    def __init__(self, out: Callable[[str], None] = print):
        self.out = out
        self.done: list[str] = []

    def run(self, action: Action, shot: Shot) -> None:
        if action.verb in ("click", "double", "right", "move"):
            sx, sy = shot.to_screen(*action.args)
            line = f"{action}  -> screen ({sx}, {sy})"
        elif action.verb == "drag":
            a = shot.to_screen(*action.args[:2])
            b = shot.to_screen(*action.args[2:])
            line = f"{action}  -> screen {a} to {b}"
        else:
            line = str(action)
        self.done.append(line)
        self.out(f"  [dry run] {line}")


class LiveHands:
    live = True

    def __init__(self, stop: "StopSwitch | None" = None):
        try:
            import pyautogui
        except ImportError as exc:  # pragma: no cover - depends on the machine
            raise RuntimeError('Live mode needs: pip install "saydo[live]"') from exc
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        self.gui = pyautogui
        self.stop = stop

    def run(self, action: Action, shot: Shot) -> None:
        if self.stop and self.stop.tripped:
            raise Stopped()
        g, verb, a = self.gui, action.verb, action.args
        try:
            if verb in ("click", "double", "right", "move"):
                x, y = shot.to_screen(*a)
                if verb == "click":
                    g.click(x, y)
                elif verb == "double":
                    g.doubleClick(x, y)
                elif verb == "right":
                    g.rightClick(x, y)
                else:
                    g.moveTo(x, y, duration=0.15)
            elif verb == "drag":
                x1, y1 = shot.to_screen(*a[:2])
                x2, y2 = shot.to_screen(*a[2:])
                g.moveTo(x1, y1)
                g.dragTo(x2, y2, duration=0.4, button="left")
            elif verb == "type":
                g.write(a[0], interval=0.01)
            elif verb == "key":
                keys = a[0].split("+")
                g.hotkey(*keys) if len(keys) > 1 else g.press(keys[0])
            elif verb == "scroll":
                direction, amount = a
                # pyautogui passes raw wheel units on Windows (120 per notch).
                clicks = amount * 120 if _is_windows() else amount
                if direction in ("up", "down"):
                    g.scroll(clicks if direction == "up" else -clicks)
                else:
                    g.hscroll(clicks if direction == "right" else -clicks)
            elif verb == "wait":
                time.sleep(a[0])
        except g.FailSafeException as exc:
            raise Stopped() from exc


def _is_windows() -> bool:
    import sys

    return sys.platform.startswith("win")


class StopSwitch:
    """Esc pressed twice within a second stops the run (needs pynput)."""

    def __init__(self):
        self.tripped = False
        self._last = 0.0
        self._listener = None

    def start(self) -> bool:
        try:
            from pynput import keyboard
        except ImportError:
            return False

        def on_press(key):
            if key == keyboard.Key.esc:
                now = time.monotonic()
                if now - self._last < 1.0:
                    self.tripped = True
                self._last = now

        self._listener = keyboard.Listener(on_press=on_press, daemon=True)
        self._listener.start()
        return True

    def close(self) -> None:
        if self._listener:
            self._listener.stop()
