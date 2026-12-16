"""The loop: look, ask the brain, act line by line, look again.

Each line of the brain's answer runs as soon as it is complete, so the
first click can happen while the model is still writing the rest.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from saydo import quick
from saydo.actions import Action, ParseError, parse_line
from saydo.brains import Brain, Turn
from saydo.guard import ALLOW, ASK, BLOCK, Guard
from saydo.hands import Stopped
from saydo.screen import Shot

Confirm = Callable[[Action, str], bool]


@dataclass
class Result:
    finished: bool
    steps: int
    history: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    stopped: bool = False
    used_model: bool = True


class Journal:
    """One JSON line per event in ~/.saydo/runs/<time>.jsonl. Screenshots are not saved."""

    def __init__(self, folder: Path | None):
        self.path = None
        if folder:
            folder.mkdir(parents=True, exist_ok=True)
            self.path = folder / time.strftime("%Y%m%d-%H%M%S.jsonl")

    def write(self, **event) -> None:
        if self.path:
            event["t"] = round(time.time(), 3)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")


def lines_of(chunks: Iterator[str]) -> Iterator[str]:
    buf = ""
    for chunk in chunks:
        buf += chunk
        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            yield line
    if buf.strip():
        yield buf


class Agent:
    def __init__(self, brain: Brain, hands, look: Callable[[], Shot], confirm: Confirm,
                 out: Callable[[str], None] = print, max_rounds: int = 8,
                 journal: Journal | None = None, use_quick: bool = True,
                 say: Callable[[str], None] | None = None):
        self.brain = brain
        self.hands = hands
        self.look = look
        self.confirm = confirm
        self.out = out
        self.max_rounds = max_rounds
        self.journal = journal or Journal(None)
        self.use_quick = use_quick
        self.say = say or (lambda text: None)
        self.last_quick: list[Action] | None = None

    @property
    def mode(self) -> str:
        return getattr(self.hands, "mode", "dry")

    def _do(self, action: Action, shot: Shot, guard: Guard, result: Result) -> bool:
        """Run one action. Returns True when the task is done."""
        if action.verb == "done":
            return True
        if action.verb == "note":
            result.notes.append(action.args[0])
            self.out(f"  saydo: {action.args[0]}")
            self.say(action.args[0])
            return False
        verdict = guard.check(action)
        self.journal.write(kind="action", action=str(action), verdict=verdict.decision,
                           reason=verdict.reason)
        if verdict.decision == BLOCK:
            result.skipped.append(f"{action} ({verdict.reason})")
            self.out(f"  blocked: {action} - {verdict.reason}")
            return False
        if verdict.decision == ASK and not self.confirm(action, verdict.reason):
            result.skipped.append(f"{action} (you said no)")
            self.out(f"  skipped: {action}")
            return False
        assert verdict.decision in (ALLOW, ASK)
        self.hands.run(action, shot)
        result.history.append(str(action))
        result.steps += 1
        return False

    def run(self, request: str) -> Result:
        guard = Guard(request)
        result = Result(finished=False, steps=0)
        self.journal.write(kind="start", request=request, brain=self.brain.name,
                           live=getattr(self.hands, "live", False))
        try:
            if self.use_quick and self.mode != "guide":
                planned = quick.match(request, self.last_quick)
                if planned:
                    self.last_quick = planned
                    result.used_model = False
                    shot = self.look()
                    self.out("  quick command, no model needed")
                    for action in planned:
                        if self._do(action, shot, guard, result):
                            result.finished = True
                            break
                    self.journal.write(kind="end", finished=result.finished, steps=result.steps)
                    return result

            for round_no in range(1, self.max_rounds + 1):
                shot = self.look()
                self.out(f"round {round_no}: looking at the screen ({shot.size[0]}x{shot.size[1]})")
                started = time.monotonic()
                turn = Turn(request=request, history=list(result.history), shot=shot,
                            mode="guide" if self.mode == "guide" else "drive")
                acted = False
                moved = False  # did anything on screen change this round?
                for raw in lines_of(self.brain.stream(turn)):
                    try:
                        action = parse_line(raw)
                    except ParseError as exc:
                        self.out(f"  ignored {raw.strip()!r}: {exc}")
                        continue
                    if action is None:
                        continue
                    acted = True
                    if (action.verb == "done" and moved and getattr(self.hands, "live", False)
                            and round_no < self.max_rounds):
                        # Never trust "done" written blind: look again first.
                        result.history.append("(you wrote done: check this fresh screenshot and "
                                              "write done only if the request is really complete)")
                        self.out("  checking the screen before calling it done")
                        break
                    if action.verb not in ("note", "wait", "point", "done"):
                        moved = True
                    if self._do(action, shot, guard, result):
                        result.finished = True
                        break
                self.journal.write(kind="round", n=round_no,
                                   seconds=round(time.monotonic() - started, 3))
                if result.finished:
                    break
                if not acted:
                    self.out("  the model gave no usable action; stopping")
                    break
        except Stopped:
            result.stopped = True
            self.out("  stopped by you")
        self.journal.write(kind="end", finished=result.finished, steps=result.steps,
                           stopped=result.stopped)
        return result
