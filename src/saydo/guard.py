"""The guard: every action passes here before it reaches the mouse or keyboard.

Three outcomes:
  allow  - run it
  ask    - run it only if the user says yes
  block  - never run it

Rules are deliberately simple and readable. The goal is that nothing that
sends, pays, deletes, or touches a password happens without a human yes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from saydo.actions import Action

ALLOW, ASK, BLOCK = "allow", "ask", "block"

# Key combos that are never pressed by the agent.
BLOCKED_COMBOS = {
    "ctrl+alt+delete", "ctrl+alt+del", "win+l", "command+q", "alt+f4",
    "ctrl+shift+escape", "command+option+escape", "command+alt+escape",
    "shift+delete", "command+shift+delete",
}
# Combos that are fine on their own but worth a yes.
ASK_COMBOS = {"delete", "command+delete", "ctrl+enter", "command+enter", "ctrl+w", "command+w"}

RISKY_WORDS = re.compile(
    r"\b(send|submit|pay|payment|purchase|buy|checkout|order|delete|remove|erase|format|"
    r"transfer|wire|password|passcode|pin|otp|unsubscribe|publish|post|tweet|confirm)\b",
    re.I,
)
SECRET_SHAPES = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|\b\d{13,19}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
SHELL_DANGER = re.compile(r"(rm\s+-rf|format\s+[a-z]:|del\s+/[sq]|mkfs|shutdown|:\(\)\s*\{)", re.I)


@dataclass(frozen=True)
class Verdict:
    decision: str
    reason: str = ""


class Guard:
    def __init__(self, request: str = ""):
        self.request = request
        self.request_is_risky = bool(RISKY_WORDS.search(request or ""))
        self._typed_recently = ""

    def check(self, action: Action) -> Verdict:
        verb = action.verb
        if verb == "type":
            text = action.args[0]
            self._typed_recently = (self._typed_recently + " " + text)[-400:]
            if SECRET_SHAPES.search(text):
                return Verdict(BLOCK, "looks like a secret, a key or a card number")
            if SHELL_DANGER.search(text):
                return Verdict(BLOCK, "looks like a destructive shell command")
            if RISKY_WORDS.search(text):
                return Verdict(ASK, "the text mentions something sensitive")
            return Verdict(ALLOW)
        if verb == "key":
            combo = action.args[0]
            if combo in BLOCKED_COMBOS:
                return Verdict(BLOCK, f"{combo} is never pressed by Saydo")
            if combo in ASK_COMBOS:
                return Verdict(ASK, f"{combo} can close or delete something")
            if combo == "enter" and self.request_is_risky:
                return Verdict(ASK, "Enter may send or confirm what you asked for")
            return Verdict(ALLOW)
        if verb in ("click", "double") and self.request_is_risky:
            return Verdict(ASK, "this task can send, pay or delete; confirm each click")
        return Verdict(ALLOW)
