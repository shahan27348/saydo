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
from saydo.brains import Brain, Decider, Turn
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
                 say: Callable[[str], None] | None = None, grid: bool = True,
                 decider: Decider | None = None, notes: Callable[[], str] | None = None):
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
        self.grid = grid
        self.decider = decider
        self.notes = notes or (lambda: "")
        brain.on_wait = lambda message: self.out(f"  {message}")
        if decider:
            decider.brain.on_wait = brain.on_wait

    def _look(self) -> Shot:
        shot = self.look()
        shot.grid = self.grid
        return shot

    def _really_done(self, request: str, result: Result) -> bool:
        """The model wrote done right after acting, without seeing the result. Check."""
        self.out("  checking the screen before calling it done")
        time.sleep(0.6)
        if self.decider:
            try:
                yes, why = self.decider.finished(request, self._look())
            except Exception as exc:  # noqa: BLE001 - fall back to another full round
                self.out(f"  (quick check failed: {exc})")
            else:
                self.journal.write(kind="check", finished=yes, why=why)
                if yes:
                    return True
                self.out(f"  not finished yet: {why}")
        result.history.append("(you wrote done, but it is not finished: check this fresh "
                              "screenshot and continue)")
        return False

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
                    shot = self._look()
                    self.out("  quick command, no model needed")
                    for action in planned:
                        if self._do(action, shot, guard, result):
                            result.finished = True
                            break
                    self.journal.write(kind="end", finished=result.finished, steps=result.steps)
                    return result

            for round_no in range(1, self.max_rounds + 1):
                shot = self._look()
                self.out(f"round {round_no}: looking at the screen ({shot.size[0]}x{shot.size[1]})")
                started = time.monotonic()
                turn = Turn(request=request, history=list(result.history), shot=shot,
                            mode="guide" if self.mode == "guide" else "drive",
                            notes=self.notes())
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
                        if self._really_done(request, result):
                            result.finished = True
                        break
                    if action.verb not in ("note", "wait", "point", "arrow", "circle", "done"):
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
        except Stopped as exc:
            result.stopped = True
            self.out(f"  {str(exc) or 'stopped by you'}")
        finally:
            finish = getattr(self.hands, "finish", None)
            if finish:
                finish()
        self.journal.write(kind="end", finished=result.finished, steps=result.steps,
                           stopped=result.stopped)
        return result
