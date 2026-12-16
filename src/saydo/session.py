"""Live session: a spoken conversation with Saydo.

You talk, Saydo answers out loud, remembers what was said, can answer
questions about what is on the screen, and hands real work to the agent:

    you:   "Saydo, what is on my screen?"
    saydo: say "You have YouTube open, playing a lofi mix."
    you:   "Pause it and open my mail."
    saydo: say "Okay, pausing and opening Gmail."
           do "pause the YouTube video, then open Gmail in the browser"

Follow-ups within `window` seconds of Saydo's last reply need no wake word.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from saydo.actions import _unquote
from saydo.brains import Brain, Turn
from saydo.screen import Shot

SESSION_PROMPT = """You are Saydo, a friendly voice assistant that lives on the user's computer
and can operate it. This is a live spoken conversation. You see the current screenshot.
Answer ONLY with lines of this form:
  say "what you speak back"       (always; one or two short sentences, spoken aloud)
  do "a task for the computer"    (only when the user wants something done on the computer:
                                   write the full task in plain words, with all details)
  end                             (ONLY when the user says goodbye; otherwise never write it)
Reply in the language the user speaks. Never read out passwords or secrets.
Use the conversation so far to understand short follow-ups like "now pause it"."""


GOODBYE = re.compile(r"\b(bye|goodbye|good night|that's all|thats all|stop listening|"
                     r"khuda hafiz|allah hafiz|bas karo|band karo|chalo bas)\b")


@dataclass
class Reply:
    say: str = ""
    do: str = ""
    end: bool = False


def parse_reply(text: str) -> Reply:
    reply = Reply()
    for line in text.splitlines():
        line = line.strip().strip("`").strip()
        m = re.match(r"^(say|do)\s*[:=]?\s*(.+)$", line, re.I)
        if m:
            value = _unquote(m.group(2).strip())
            if m.group(1).lower() == "say":
                reply.say = (reply.say + " " + value).strip()
            elif not reply.do:
                reply.do = value
        elif line.lower() in ("end", "end."):
            reply.end = True
    if not (reply.say or reply.do or reply.end):
        cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        reply.say = cleaned.splitlines()[0][:300] if cleaned else ""
    return reply


@dataclass
class Session:
    brain: Brain
    window: float = 25.0                   # seconds a follow-up needs no wake word
    history: list[tuple[str, str]] = field(default_factory=list)
    last_reply_at: float = 0.0

    @property
    def listening_closely(self) -> bool:
        return time.monotonic() - self.last_reply_at < self.window

    def respond(self, heard: str, shot: Shot) -> Reply:
        talk = "\n".join(f"{who}: {what}" for who, what in self.history[-12:]) or "(just started)"
        turn = Turn(request="", history=[], shot=shot, system=SESSION_PROMPT, max_tokens=300,
                    text=f"Conversation so far:\n{talk}\n\nThe user now says: \"{heard}\"\n\nYour lines:")
        reply = parse_reply("".join(self.brain.stream(turn)))
        # Models like to add "end" by habit: only end when the user said goodbye.
        reply.end = reply.end and bool(GOODBYE.search(heard.lower()))
        self.history.append(("user", heard))
        self.history.append(("saydo", reply.say + (f" [doing: {reply.do}]" if reply.do else "")))
        self.last_reply_at = time.monotonic()
        return reply

    def task_finished(self, task: str, ok: bool, notes: list[str]) -> None:
        result = "finished" if ok else "could not finish"
        self.history.append(("computer", f"{result}: {task}" + (f" ({'; '.join(notes)})" if notes else "")))
        self.last_reply_at = time.monotonic()
