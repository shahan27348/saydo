"""Your own notes per app, added to what the model reads.

~/.saydo/notes.md looks like this:

    [*]
    Answer in short notes.

    [gmail]
    Always save emails as drafts. Never press Send.

    [excel]
    Dates are day/month/year.

A section applies when its name appears in the title of the window in front
("[*]" always applies). Names are matched without caring about case.
"""

from __future__ import annotations

import re
import subprocess
import sys

from saydo.config import HOME

NOTES = HOME / "notes.md"
TEMPLATE = """# Saydo notes: tell Saydo how you like each app to be used.
# A [section] applies when its name is in the title of the window in front.

[*]
Ask before closing anything that is not saved.

[gmail]
Save emails as drafts. Never press Send.
"""


def active_window() -> str:
    """Title (or app name) of the window in front, "" when it cannot be read."""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            return buf.value
        if sys.platform == "darwin":
            script = ('tell application "System Events" to get name of first '
                      "application process whose frontmost is true")
            return subprocess.run(["osascript", "-e", script], capture_output=True, text=True,
                                  timeout=2).stdout.strip()
        return subprocess.run(["xdotool", "getactivewindow", "getwindowname"],
                              capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:  # noqa: BLE001 - notes are a bonus, never a failure
        return ""


def parse(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s*\[(.+?)\]\s*$", line)
        if m:
            current = m.group(1).strip().lower()
            sections.setdefault(current, [])
        elif current is not None and line.strip():
            sections[current].append(line.strip())
    return {name: "\n".join(lines) for name, lines in sections.items() if lines}


def notes_for(title: str, text: str | None = None) -> str:
    if text is None:
        try:
            text = NOTES.read_text(encoding="utf-8")
        except OSError:
            return ""
    title = title.lower()
    picked = [body for name, body in parse(text).items()
              if name == "*" or (name and name in title)]
    return "\n".join(picked)[:1500]


def current_notes() -> str:
    return notes_for(active_window())


def ensure_file() -> str:
    """Create the notes file with an example the first time; return its path."""
    if not NOTES.exists():
        NOTES.parent.mkdir(parents=True, exist_ok=True)
        NOTES.write_text(TEMPLATE, encoding="utf-8")
    return str(NOTES)
