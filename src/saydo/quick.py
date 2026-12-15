"""Quick commands: common requests that need no model, no key and no network.

"scroll down", "scroll up a lot", "new tab", "close tab", "press ctrl+s",
"type hello", "copy", "paste", "undo", "open notepad" ... are turned into
actions directly. Everything else returns None and goes to the model.
"""

from __future__ import annotations

import re
import sys

from saydo.actions import Action, ParseError, normalize_combo

MOD = "command" if sys.platform == "darwin" else "ctrl"

SHORTCUTS = {
    "new tab": f"{MOD}+t",
    "close tab": f"{MOD}+w",
    "reopen tab": f"{MOD}+shift+t",
    "next tab": "ctrl+tab",
    "previous tab": "ctrl+shift+tab",
    "prev tab": "ctrl+shift+tab",
    "copy": f"{MOD}+c",
    "paste": f"{MOD}+v",
    "cut": f"{MOD}+x",
    "undo": f"{MOD}+z",
    "redo": f"{MOD}+shift+z" if MOD == "command" else "ctrl+y",
    "select all": f"{MOD}+a",
    "save": f"{MOD}+s",
    "find": f"{MOD}+f",
    "refresh": f"{MOD}+r",
    "reload": f"{MOD}+r",
    "zoom in": f"{MOD}+=",
    "zoom out": f"{MOD}+-",
    "go back": "alt+left" if MOD == "ctrl" else "command+[",
    "go forward": "alt+right" if MOD == "ctrl" else "command+]",
    "enter": "enter",
    "escape": "escape",
}

_FILLER = re.compile(r"^(please\s+|can you\s+|could you\s+|saydo[,\s]+)+|[.!?]+$", re.I)
_SCROLL = re.compile(r"^scroll\s+(up|down|left|right)(?:\s+(a lot|a little|more|\d+))?$")
_PRESS = re.compile(r"^(?:press|hit)\s+(.+)$")
_TYPE = re.compile(r"^(?:type|write)\s+(.+)$", re.I)
_OPEN = re.compile(r"^(?:open|launch|start)\s+([\w .-]{1,40})$")


def clean(text: str) -> str:
    return _FILLER.sub("", text.strip()).strip()


def open_app(name: str) -> list[Action]:
    """Open an app through the system launcher: Win, Spotlight or the Linux run box."""
    if sys.platform == "darwin":
        opener = "command+space"
    elif sys.platform.startswith("win"):
        opener = "win"
    else:
        opener = "alt+f2"
    return [Action("key", (opener,)), Action("wait", (0.6,)), Action("type", (name,)),
            Action("wait", (0.4,)), Action("key", ("enter",)), Action("done")]


_AGAIN = {"again", "do it again", "once more", "repeat", "repeat that"}
_MORE = {"more": 1.0, "a little more": 0.4, "a bit more": 0.4, "a lot more": 2.5, "keep going": 1.0}


def match(request: str, last: list[Action] | None = None) -> list[Action] | None:
    """Plan a request without a model. `last` is the previous quick command, for "again"."""
    raw = clean(request)
    text = raw.lower()
    if not text:
        return None

    if last and text in _AGAIN:
        return list(last)
    if last and text in _MORE:
        scroll = next((a for a in last if a.verb == "scroll"), None)
        if scroll:
            amount = max(1, min(50, round(scroll.args[1] * _MORE[text])))
            return [Action("scroll", (scroll.args[0], amount)), Action("done")]

    if text in SHORTCUTS:
        return [Action("key", (SHORTCUTS[text],)), Action("done")]

    m = _SCROLL.match(text)
    if m:
        amount = {"a lot": 15, "a little": 2, "more": 6, None: 5}.get(m.group(2))
        if amount is None:
            amount = int(m.group(2))
        return [Action("scroll", (m.group(1), max(1, min(amount, 50)))), Action("done")]

    m = _PRESS.match(text)
    if m:
        try:
            return [Action("key", (normalize_combo(m.group(1)),)), Action("done")]
        except ParseError:
            return None

    m = _TYPE.match(raw)
    if m:
        body = m.group(1).strip().strip("\"'")
        return [Action("type", (body,)), Action("done")] if body else None

    m = _OPEN.match(text)
    if m:
        return open_app(raw.split(None, 1)[1].strip())

    return None
