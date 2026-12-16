"""Brains: the model that looks at the screen and writes actions.

Pick one with a "vendor:model" string:

    openai:gpt-4.1-mini                    OPENAI_API_KEY
    anthropic:claude-sonnet-4-5            ANTHROPIC_API_KEY
    gemini:gemini-2.5-flash                GEMINI_API_KEY
    openrouter:qwen/qwen2.5-vl-72b-instruct  OPENROUTER_API_KEY
    groq:qwen/qwen3.8-27b                  GROQ_API_KEY (fast, free tier)
    ollama:qwen2.5vl                       no key, runs on your machine
    lmstudio:<model>                       no key, runs on your machine
    compat:<model>                         SAYDO_COMPAT_URL (+ SAYDO_COMPAT_KEY)
    demo                                   offline, scripted, no key

No vendor SDKs: each brain is a small HTTP call made with httpx.
Keys are read from the environment at call time and never written anywhere.
"""

from __future__ import annotations

import json
import os
from contextlib import closing
from dataclasses import dataclass
from typing import Iterator

import httpx

from saydo.screen import Shot

SYSTEM_PROMPT = """You are Saydo, an agent that operates a computer for the user.
You get the user's request, a screenshot ({w}x{h} pixels) and what you already did.
Answer ONLY with actions, one per line, from this list:
{verbs}
X and Y are pixels on the screenshot. Write at most {max_lines} actions, then stop:
you will get a fresh screenshot. Write `done` only when the CURRENT screenshot shows the
request is complete; never write done right after other actions you have not seen work.
To open a website: if a browser is already in front, press key ctrl+l, type the address,
key enter. Otherwise use the system's open-address shortcut given below. Never type web
addresses into the Start menu search.
Never type passwords, card numbers or secrets. If the request is unclear or unsafe,
write a note explaining why and then done.{os_hint}"""

DRIVE_VERBS = """  click X Y | double X Y | right X Y | move X Y | drag X1 Y1 X2 Y2
  type "text" | key COMBO (e.g. key ctrl+l, key enter) | scroll up|down|left|right N
  point X Y "label" | wait SECONDS | note "short message for the user" | done"""

GUIDE_VERBS = """  point X Y "what to click and why" | arrow X1 Y1 X2 Y2 "label" (draws an arrow to X2 Y2)
  circle X Y R "label" (draws a ring) | note "a short explanation" | done
GUIDE MODE: you must not act. Teach the user: point, circle or draw an arrow at each place
they should click, one step at a time, with a short label, and explain in notes."""
GRID_HINT = ("\nThe screenshot has a faint pink grid every 100 pixels with the numbers on the "
             "edges: use it to read exact coordinates. Aim at the centre of what you click.")


@dataclass
class Turn:
    request: str
    history: list[str]
    shot: Shot
    max_lines: int = 6
    mode: str = "drive"
    notes: str = ""                # the user's own notes for the app in front
    system: str | None = None      # set both to ask a plain question instead
    text: str | None = None
    max_tokens: int = 400
    with_image: bool = True        # False for text-only questions (and text-only models)


def system_prompt(turn: Turn) -> str:
    import platform

    if turn.system is not None:
        return turn.system
    w, h = turn.shot.size
    system = platform.system()
    hint = f"\nThe computer runs {system}."
    if system == "Windows":
        hint += (" Open apps with: key win, type the app name, wait 0.8, key enter."
                 " Open a website in the default browser with: key win+r, wait 0.5,"
                 ' type "https://the-address", key enter.')
    elif system == "Darwin":
        hint += " Open apps with: key command+space, type the app name, wait 0.8, key enter."
    if turn.shot.grid:
        hint += GRID_HINT
    if turn.notes:
        hint += "\nThe user's own notes for this app (follow them):\n" + turn.notes.strip()
    verbs = GUIDE_VERBS if turn.mode == "guide" else DRIVE_VERBS
    return SYSTEM_PROMPT.format(w=w, h=h, max_lines=turn.max_lines, os_hint=hint, verbs=verbs)


def user_text(turn: Turn) -> str:
    if turn.text is not None:
        return turn.text
    done = "\n".join(turn.history[-30:]) or "(nothing yet)"
    return f"Request: {turn.request}\n\nAlready done:\n{done}\n\nNext actions:"


def retry_after(status: int, body: str, headers) -> float | None:
    """Seconds to wait before trying again after a rate limit, or None to give up."""
    import re

    if status not in (429, 529, 503):
        return None
    try:
        wait = float(headers.get("retry-after", ""))
    except ValueError:
        m = re.search(r"try again in (?:(\d+)m(?!s))?([\d.]+)(ms|s)", body)
        if m:
            wait = float(m.group(2)) / (1000 if m.group(3) == "ms" else 1)
            wait += 60 * int(m.group(1) or 0)
        else:
            wait = 5.0
    return wait if wait <= 45 else None


def post_stream(brain: "Brain", client: httpx.Client, url: str, headers: dict, body: dict):
    """POST and return an open streaming response; waits out short rate limits."""
    import time

    waited = 0.0
    for attempt in range(6):
        r = client.send(client.build_request("POST", url, headers=headers, json=body), stream=True)
        if r.status_code < 400:
            return r
        r.read()
        r.close()
        wait = retry_after(r.status_code, r.text, r.headers)
        if wait is None or attempt == 5 or waited + wait > 75:
            if r.status_code == 429:
                raise RuntimeError(f"{brain.name}: the free plan's per-minute limit is used up. "
                                   "Wait a minute, or use a model with higher limits. "
                                   f"({r.text[:160]})")
            raise RuntimeError(f"{brain.name} answered {r.status_code}: {r.text[:300]}")
        brain.on_wait(f"rate limit, waiting {wait:.0f}s")
        time.sleep(wait + 0.5)
        waited += wait + 0.5
    raise AssertionError("unreachable")


class Brain:
    name = "brain"
    on_wait = staticmethod(lambda message: None)  # the agent points this at its log

    def stream(self, turn: Turn) -> Iterator[str]:
        """Yield text chunks of the answer. Lines are cut by the caller."""
        raise NotImplementedError


class DemoBrain(Brain):
    """Scripted and offline. Shows the loop without a key or network."""

    name = "demo"

    def stream(self, turn: Turn) -> Iterator[str]:
        w, h = turn.shot.size
        if turn.mode == "guide":
            script = [
                'note "Demo brain: here is where you would start."',
                f'point {w // 2} {round(h * 0.06)} "Click the address bar"',
                'note "Then type your search and press Enter."',
                "done",
            ]
        elif not turn.history:
            script = [
                'note "Demo brain: no model, no network. Showing what a run looks like."',
                f"move {w // 2} {h // 2}",
                f"click {w // 2} {round(h * 0.06)}",
                f'type "{turn.request[:60]}"',
            ]
        else:
            script = ["key enter", "wait 1", "done"]
        for line in script:
            yield line + "\n"


OPENAI_COMPAT = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "ollama": ("http://localhost:11434/v1", None),
    "lmstudio": ("http://localhost:1234/v1", None),
}


class OpenAICompatBrain(Brain):
    def __init__(self, vendor: str, model: str, base_url: str, key_env: str | None,
                 client: httpx.Client | None = None):
        self.name = f"{vendor}:{model}"
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.key_env = key_env
        self.client = client or httpx.Client(timeout=90)

    def headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        key = os.environ.get(self.key_env, "") if self.key_env else ""
        if self.key_env and not key:
            raise RuntimeError(f"Set {self.key_env} to use {self.name}")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def payload(self, turn: Turn) -> dict:
        return {
            "model": self.model,
            "stream": True,
            "temperature": 0.1,
            "max_tokens": turn.max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt(turn)},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text(turn)},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/jpeg;base64,{turn.shot.jpeg_b64()}"}},
                ] if turn.with_image else user_text(turn)},
            ],
        }

    def stream(self, turn: Turn) -> Iterator[str]:
        url = f"{self.base_url}/chat/completions"
        r = post_stream(self, self.client, url, self.headers(), self.payload(turn))
        with closing(r):
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    delta = json.loads(data)["choices"][0].get("delta", {})
                except (ValueError, KeyError, IndexError):
                    continue
                if delta.get("content"):
                    yield delta["content"]


class AnthropicBrain(Brain):
    def __init__(self, model: str, client: httpx.Client | None = None):
        self.name = f"anthropic:{model}"
        self.model = model
        self.client = client or httpx.Client(timeout=90)

    def payload(self, turn: Turn) -> dict:
        return {
            "model": self.model,
            "max_tokens": turn.max_tokens,
            "stream": True,
            "system": system_prompt(turn),
            "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": turn.shot.jpeg_b64()}},
                {"type": "text", "text": user_text(turn)},
            ][0 if turn.with_image else 1:]}],
        }

    def stream(self, turn: Turn) -> Iterator[str]:
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not key:
            raise RuntimeError("Set ANTHROPIC_API_KEY to use " + self.name)
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        r = post_stream(self, self.client, "https://api.anthropic.com/v1/messages", headers, self.payload(turn))
        with closing(r):
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    event = json.loads(line[5:])
                except ValueError:
                    continue
                if event.get("type") == "content_block_delta":
                    text = event.get("delta", {}).get("text")
                    if text:
                        yield text


class GeminiBrain(Brain):
    def __init__(self, model: str, client: httpx.Client | None = None):
        self.name = f"gemini:{model}"
        self.model = model
        self.client = client or httpx.Client(timeout=90)

    def payload(self, turn: Turn) -> dict:
        return {
            "systemInstruction": {"parts": [{"text": system_prompt(turn)}]},
            "contents": [{"role": "user", "parts": [
                {"inlineData": {"mimeType": "image/jpeg", "data": turn.shot.jpeg_b64()}},
                {"text": user_text(turn)},
            ][0 if turn.with_image else 1:]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": turn.max_tokens},
        }

    def stream(self, turn: Turn) -> Iterator[str]:
        key = os.environ.get("GEMINI_API_KEY", "")
        if not key:
            raise RuntimeError("Set GEMINI_API_KEY to use " + self.name)
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.model}:streamGenerateContent?alt=sse")
        headers = {"x-goog-api-key": key, "content-type": "application/json"}
        r = post_stream(self, self.client, url, headers, self.payload(turn))
        with closing(r):
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    parts = json.loads(line[5:])["candidates"][0]["content"]["parts"]
                except (ValueError, KeyError, IndexError):
                    continue
                for part in parts:
                    if part.get("text"):
                        yield part["text"]


def make_brain(spec: str, client: httpx.Client | None = None) -> Brain:
    spec = (spec or "demo").strip()
    if spec == "demo":
        return DemoBrain()
    vendor, sep, model = spec.partition(":")
    if not sep or not model:
        raise ValueError(f'Model must look like "vendor:model", got {spec!r}')
    vendor = vendor.lower()
    if vendor in OPENAI_COMPAT:
        base, key_env = OPENAI_COMPAT[vendor]
        if vendor == "ollama":
            base = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/") + "/v1"
        return OpenAICompatBrain(vendor, model, base, key_env, client)
    if vendor == "compat":
        base = os.environ.get("SAYDO_COMPAT_URL")
        if not base:
            raise ValueError("Set SAYDO_COMPAT_URL to the server's /v1 address")
        key_env = "SAYDO_COMPAT_KEY" if os.environ.get("SAYDO_COMPAT_KEY") else None
        return OpenAICompatBrain(vendor, model, base, key_env, client)
    if vendor == "anthropic":
        return AnthropicBrain(model, client)
    if vendor == "gemini":
        return GeminiBrain(model, client)
    raise ValueError(f"Unknown vendor {vendor!r}. Try: openai, anthropic, gemini, "
                     "openrouter, groq, ollama, lmstudio, compat, demo")


class Decider:
    """Small yes/no questions for a fast, cheap model, so the big model only plans:
    "was that meant for me?", "is the task finished on this screen?"."""

    SYSTEM = ("You answer a computer agent's yes/no question. Reply with one word, "
              "yes or no, then optionally a few words of reason on the same line.")

    def __init__(self, brain: Brain):
        self.brain = brain

    def ask(self, question: str, shot: Shot | None = None) -> tuple[bool, str]:
        from saydo.screen import blank

        turn = Turn(request="", history=[], shot=shot or blank(64, 36),
                    system=self.SYSTEM, text=question, max_tokens=300,
                    with_image=shot is not None)
        answer = "".join(self.brain.stream(turn)).strip()
        # Reasoning models may think aloud first: read the last line that starts yes/no.
        for line in reversed(answer.lower().splitlines()):
            word = line.strip(" *`'\".:").split(" ")[0].strip(",.!:")
            if word in ("yes", "no"):
                return word == "yes", line.strip()
        return False, answer[:80]

    def finished(self, request: str, shot: Shot) -> tuple[bool, str]:
        return self.ask(f'The user asked: "{request}". Look at this screenshot. '
                        "Is that request completely done now?", shot)

    def for_me(self, heard: str) -> tuple[bool, str]:
        return self.ask("A desk microphone heard this while the user may be talking to "
                        f'other people: "{heard}". Is it a request for a computer assistant '
                        "to do something on the computer?")
