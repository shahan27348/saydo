"""Hands: turn actions into what happens on screen.

Three kinds, one per mode:
  DryHands    print what would happen, touch nothing (the default)
  LiveHands   real mouse and keyboard through pyautogui (Drive mode)
  GuideHands  never acts; only shows the user where to click (Guide mode)

All of them accept an optional `companion` (the on-screen pointer in the
desktop app) with `show(x, y, label)` and `hide()`. Before a real click the
companion lands on the spot first, so you can see where Saydo is going.

Brakes: pyautogui's fail-safe stays on (push the mouse into a screen corner),
`StopSwitch` stops on Esc pressed twice within a second, and in Drive mode
Saydo steps back the moment you move the mouse yourself.
"""

from __future__ import annotations

import sys
import time
from typing import Callable, Protocol

from saydo.actions import Action
from saydo.screen import Shot

POINTER_VERBS = ("click", "double", "right", "move")


DRAW_VERBS = ("arrow", "circle")
TAKEOVER_PX = 25  # the pointer moved this far without us: the user has taken over


class Stopped(Exception):
    """The user pulled the brake."""


class Companion(Protocol):
    def show(self, x: int, y: int, label: str = "") -> None: ...
    def hide(self) -> None: ...
    def draw(self, kind: str, points: tuple, label: str = "") -> None: ...


class _NoCompanion:
    def show(self, x, y, label=""):
        pass

    def hide(self):
        pass

    def draw(self, kind, points, label=""):
        pass


def draw_on(companion, action: Action, shot: Shot) -> str:
    """Draw an arrow or ring in real screen pixels; returns a line for the log."""
    *nums, label = action.args
    if action.verb == "arrow":
        points = (*shot.to_screen(*nums[:2]), *shot.to_screen(*nums[2:4]))
    else:
        points = (*shot.to_screen(*nums[:2]), round(nums[2] * shot.scale))
    draw = getattr(companion, "draw", None)
    if draw:
        draw(action.verb, points, label)
    return f"{action.verb} {label or ''}  -> screen {points}".replace("  ", " ")


def describe(action: Action, shot: Shot) -> str:
    if action.verb in POINTER_VERBS or action.verb == "point":
        sx, sy = shot.to_screen(*action.args[:2])
        return f"{action}  -> screen ({sx}, {sy})"
    if action.verb == "drag":
        return f"{action}  -> screen {shot.to_screen(*action.args[:2])} to {shot.to_screen(*action.args[2:])}"
    return str(action)


class DryHands:
    live = False
    mode = "dry"

    def __init__(self, out: Callable[[str], None] = print, companion: Companion | None = None):
        self.out = out
        self.companion = companion or _NoCompanion()
        self.done: list[str] = []

    def run(self, action: Action, shot: Shot) -> None:
        if action.verb in DRAW_VERBS:
            self.out(f"  [dry run] draw {draw_on(self.companion, action, shot)}")
            return
        line = describe(action, shot)
        if action.verb in POINTER_VERBS or action.verb in ("point", "drag"):
            label = action.args[2] if action.verb == "point" else f"would {action.verb}"
            self.companion.show(*shot.to_screen(*action.args[:2]), label)
        self.done.append(line)
        self.out(f"  [dry run] {line}")


class GuideHands(DryHands):
    """Guide mode: point and explain, never press anything."""

    mode = "guide"

    def run(self, action: Action, shot: Shot) -> None:
        if action.verb == "point":
            x, y, label = action.args
            sx, sy = shot.to_screen(x, y)
            self.companion.show(sx, sy, label)
            self.done.append(describe(action, shot))
            self.out(f"  look here: {label or 'this spot'}  ({sx}, {sy})")
            time.sleep(1.2 if label else 0.6)
        elif action.verb in DRAW_VERBS:
            self.out(f"  look here: {draw_on(self.companion, action, shot)}")
            self.done.append(str(action))
            time.sleep(1.4)
        elif action.verb == "wait":
            time.sleep(action.args[0])
        else:
            self.out(f"  (guide mode does not act) {action}")


class LiveHands:
    live = True
    mode = "drive"

    def __init__(self, stop: "StopSwitch | None" = None, companion: Companion | None = None,
                 out: Callable[[str], None] = print, watch_user: bool = True,
                 return_mouse: bool = False):
        try:
            import pyautogui
        except ImportError as exc:  # pragma: no cover - depends on the machine
            raise RuntimeError('Live mode needs: pip install "saydo[live]"') from exc
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        self.gui = pyautogui
        self.stop = stop
        self.companion = companion or _NoCompanion()
        self.out = out
        self.watch_user = watch_user
        self.return_mouse = return_mouse
        self._mine = None    # where we last left the pointer
        self._origin = None  # where the user had it before we started

    def _check(self) -> None:
        if self.stop and self.stop.tripped:
            raise Stopped()
        here = tuple(self.gui.position())
        if self._origin is None:
            self._origin = here
        if self._mine is None:
            self._mine = here
        elif self.watch_user and max(abs(here[0] - self._mine[0]),
                                     abs(here[1] - self._mine[1])) > TAKEOVER_PX:
            raise Stopped("you moved the mouse, so Saydo stepped back")

    def _moved(self) -> None:
        self._mine = tuple(self.gui.position())

    def finish(self) -> None:
        """End of a run: give the pointer back if asked, forget where it was."""
        if self.return_mouse and self._origin and self._mine is not None:
            here = tuple(self.gui.position())
            if here == self._mine:  # only if the user has not grabbed it meanwhile
                self.gui.moveTo(*self._origin)
        self._mine = self._origin = None

    def run(self, action: Action, shot: Shot) -> None:
        self._check()
        g, verb, a = self.gui, action.verb, action.args
        self.out(f"  {describe(action, shot)}")
        try:
            if verb in POINTER_VERBS:
                x, y = shot.to_screen(*a)
                self.companion.show(x, y, verb)
                time.sleep(0.25)  # let the companion land so you can see where it goes
                self.companion.hide()  # never let it sit between the pointer and the target
                self._check()
                if verb == "click":
                    g.click(x, y)
                elif verb == "double":
                    g.doubleClick(x, y)
                elif verb == "right":
                    g.rightClick(x, y)
                else:
                    g.moveTo(x, y, duration=0.15)
                self._moved()
            elif verb in DRAW_VERBS:
                draw_on(self.companion, action, shot)
                time.sleep(0.8)
            elif verb == "point":
                x, y = shot.to_screen(*a[:2])
                self.companion.show(x, y, a[2])
                time.sleep(0.8)
            elif verb == "drag":
                x1, y1 = shot.to_screen(*a[:2])
                x2, y2 = shot.to_screen(*a[2:])
                self.companion.show(x1, y1, "drag")
                g.moveTo(x1, y1)
                g.dragTo(x2, y2, duration=0.4, button="left")
                self._moved()
            elif verb == "type":
                g.write(a[0], interval=0.01)
            elif verb == "key":
                keys = a[0].split("+")
                g.hotkey(*keys) if len(keys) > 1 else g.press(keys[0])
            elif verb == "scroll":
                direction, amount = a
                # pyautogui passes raw wheel units on Windows (120 per notch).
                clicks = amount * 120 if sys.platform.startswith("win") else amount
                if direction in ("up", "down"):
                    g.scroll(clicks if direction == "up" else -clicks)
                else:
                    g.hscroll(clicks if direction == "right" else -clicks)
                self._check()
            elif verb == "wait":
                end = time.monotonic() + a[0]
                while time.monotonic() < end:
                    self._check()
                    time.sleep(0.05)
        except g.FailSafeException as exc:
            raise Stopped() from exc


class StopSwitch:
    """Esc pressed twice within a second stops the run (needs pynput)."""

    def __init__(self):
        self.tripped = False
        self._last = 0.0
        self._listener = None

    def press_escape(self) -> None:
        now = time.monotonic()
        if now - self._last < 1.0:
            self.tripped = True
        self._last = now

    def reset(self) -> None:
        self.tripped = False
        self._last = 0.0

    def start(self) -> bool:
        try:
            from pynput import keyboard
        except ImportError:
            return False

        def on_press(key):
            if key == keyboard.Key.esc:
                self.press_escape()

        self._listener = keyboard.Listener(on_press=on_press, daemon=True)
        self._listener.start()
        return True

    def close(self) -> None:
        if self._listener:
            self._listener.stop()
