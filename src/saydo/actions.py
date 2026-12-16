"""The action language.

A model (or a quick command) answers with plain lines, one action per line:

    click 420 310          left click at a point on the screenshot
    double 420 310         double click
    right 420 310          right click
    move 420 310           move the pointer only
    point 420 310 "Here"   show the user a spot (the only pointer action in Guide mode)
    arrow 100 100 420 310 "This one"   draw an arrow from the first point to the second
    circle 420 310 40 "Here"           draw a ring of radius 40 around a spot
    drag 10 10 200 200     press at the first point, release at the second
    type "hello world"     type text
    key ctrl+t             press a key or a combo
    scroll down 5          scroll up/down/left/right by N notches
    wait 0.5               pause, in seconds (at most 10)
    note "Opening tabs"    a short message for the user
    done                   the task is finished

Coordinates are in the pixel space of the screenshot the model saw.
Anything that does not parse is ignored and reported, never guessed.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

POINT_VERBS = {"click", "double", "right", "move"}
SCROLL_DIRECTIONS = {"up", "down", "left", "right"}
MAX_WAIT = 10.0
MAX_TYPE = 2000

KEY_ALIASES = {
    "cmd": "command", "win": "win", "super": "win", "control": "ctrl",
    "return": "enter", "esc": "escape", "del": "delete", "opt": "alt", "option": "alt",
    "pgup": "pageup", "pgdn": "pagedown",
}
KEY_NAME = re.compile(r"^[a-z0-9]+$|^f([1-9]|1[0-9]|2[0-4])$|^[\[\]\\;',./`=-]$")


@dataclass(frozen=True)
class Action:
    verb: str
    args: tuple = field(default_factory=tuple)

    def __str__(self) -> str:
        if self.verb in ("type", "note"):
            return f'{self.verb} "{self.args[0]}"'
        if self.verb in ("point", "arrow", "circle"):
            *nums, label = self.args
            return " ".join([self.verb, *map(_fmt, nums)]) + (f' "{label}"' if label else "")
        return " ".join([self.verb, *map(_fmt, self.args)])


def _fmt(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class ParseError(ValueError):
    pass


def normalize_combo(combo: str) -> str:
    parts = [p.strip().lower() for p in combo.replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise ParseError("empty key")
    out = []
    for p in parts:
        p = KEY_ALIASES.get(p, p)
        if not KEY_NAME.match(p):
            raise ParseError(f"unknown key: {p}")
        out.append(p)
    return "+".join(out)


def _num(text: str) -> float:
    try:
        return float(text)
    except ValueError as exc:
        raise ParseError(f"not a number: {text}") from exc


def parse_line(line: str) -> Action | None:
    """Parse one line. Blank lines and comments give None; bad lines raise ParseError."""
    line = line.strip().strip("`").strip()
    if not line or line.startswith("#"):
        return None
    line = re.sub(r"^[-*]\s+|^\d+[.)]\s+", "", line)  # tolerate list markers
    verb, _, rest = line.partition(" ")
    verb = verb.lower()
    rest = rest.strip()

    if verb in POINT_VERBS:
        nums = rest.replace(",", " ").split()
        if len(nums) != 2:
            raise ParseError(f"{verb} needs x y")
        x, y = _num(nums[0]), _num(nums[1])
        if x < 0 or y < 0:
            raise ParseError("negative coordinates")
        return Action(verb, (x, y))
    if verb == "point":
        m = re.match(r"^(-?[\d.]+)[\s,]+(-?[\d.]+)\s*(.*)$", rest)
        if not m:
            raise ParseError("point needs x y and an optional label")
        x, y = _num(m.group(1)), _num(m.group(2))
        if x < 0 or y < 0:
            raise ParseError("negative coordinates")
        label = _unquote(m.group(3))[:120]
        return Action("point", (x, y, label))
    if verb in ("arrow", "circle"):
        count = 4 if verb == "arrow" else 3
        m = re.match(r"^((?:-?[\d.]+[\s,]+){%d}-?[\d.]+)\s*(.*)$" % (count - 1), rest)
        if not m:
            raise ParseError(f"{verb} needs {count} numbers and an optional label")
        vals = tuple(_num(n) for n in m.group(1).replace(",", " ").split())
        if min(vals) < 0:
            raise ParseError("negative coordinates")
        if verb == "circle":
            vals = (vals[0], vals[1], max(8.0, min(vals[2], 400.0)))
        return Action(verb, (*vals, _unquote(m.group(2))[:120]))
    if verb == "drag":
        nums = rest.replace(",", " ").split()
        if len(nums) != 4:
            raise ParseError("drag needs x1 y1 x2 y2")
        vals = tuple(_num(n) for n in nums)
        if min(vals) < 0:
            raise ParseError("negative coordinates")
        return Action("drag", vals)
    if verb in ("type", "note"):
        text = _unquote(rest)
        if not text:
            raise ParseError(f"{verb} needs text")
        if len(text) > MAX_TYPE:
            raise ParseError("text too long")
        return Action(verb, (text,))
    if verb in ("key", "press"):
        return Action("key", (normalize_combo(rest),))
    if verb == "scroll":
        parts = rest.split()
        if not parts or parts[0].lower() not in SCROLL_DIRECTIONS:
            raise ParseError("scroll needs up/down/left/right")
        amount = int(_num(parts[1])) if len(parts) > 1 else 3
        return Action("scroll", (parts[0].lower(), max(1, min(amount, 50))))
    if verb == "wait":
        seconds = _num(rest or "1")
        return Action("wait", (max(0.0, min(seconds, MAX_WAIT)),))
    if verb == "done":
        return Action("done")
    raise ParseError(f"unknown action: {verb}")


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        try:
            return shlex.split(text)[0]
        except ValueError:
            return text[1:-1]
    return text


def parse_block(text: str) -> tuple[list[Action], list[str]]:
    """Parse a whole answer. Returns (actions, problems)."""
    actions, problems = [], []
    for raw in text.splitlines():
        try:
            action = parse_line(raw)
        except ParseError as exc:
            problems.append(f"{raw.strip()!r}: {exc}")
            continue
        if action:
            actions.append(action)
    return actions, problems
