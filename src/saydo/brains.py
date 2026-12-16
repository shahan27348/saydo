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

GUIDE_VERBS = """  point X Y "what to click and why" | note "a short explanation" | done
GUIDE MODE: you must not act. Teach the user: point at each place they should click,
one step at a time, with a short label, and explain in notes."""


@dataclass
class Turn:
    request: str
    history: list[str]
    shot: Shot
    max_lines: int = 6
    mode: str = "drive"


def system_prompt(turn: Turn) -> str:
    import platform

    w, h = turn.shot.size
    system = platform.system()
    hint = f"\nThe computer runs {system}."
    if system == "Windows":
        hint += (" Open apps with: key win, type the app name, wait 0.8, key enter."
                 " Open a website in the default browser with: key win+r, wait 0.5,"
                 ' type "https://the-address", key enter.')
    elif system == "Darwin":
        hint += " Open apps with: key command+space, type the app name, wait 0.8, key enter."
    verbs = GUIDE_VERBS if turn.mode == "guide" else DRIVE_VERBS
    return SYSTEM_PROMPT.format(w=w, h=h, max_lines=turn.max_lines, os_hint=hint, verbs=verbs)


def user_text(turn: Turn) -> str:
    done = "\n".join(turn.history[-30:]) or "(nothing yet)"
    return f"Request: {turn.request}\n\nAlready done:\n{done}\n\nNext actions:"


class Brain:
    name = "brain"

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
            "max_tokens": 400,
            "messages": [
                {"role": "system", "content": system_prompt(turn)},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text(turn)},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/jpeg;base64,{turn.shot.jpeg_b64()}"}},
                ]},
            ],
        }

    def stream(self, turn: Turn) -> Iterator[str]:
        url = f"{self.base_url}/chat/completions"
        with self.client.stream("POST", url, headers=self.headers(), json=self.payload(turn)) as r:
            if r.status_code >= 400:
                r.read()
                raise RuntimeError(f"{self.name} answered {r.status_code}: {r.text[:300]}")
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
            "max_tokens": 400,
            "stream": True,
            "system": system_prompt(turn),
            "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": turn.shot.jpeg_b64()}},
                {"type": "text", "text": user_text(turn)},
            ]}],
        }

    def stream(self, turn: Turn) -> Iterator[str]:
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not key:
            raise RuntimeError("Set ANTHROPIC_API_KEY to use " + self.name)
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        with self.client.stream("POST", "https://api.anthropic.com/v1/messages",
                                headers=headers, json=self.payload(turn)) as r:
            if r.status_code >= 400:
                r.read()
                raise RuntimeError(f"{self.name} answered {r.status_code}: {r.text[:300]}")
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
            ]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 400},
        }

    def stream(self, turn: Turn) -> Iterator[str]:
        key = os.environ.get("GEMINI_API_KEY", "")
        if not key:
            raise RuntimeError("Set GEMINI_API_KEY to use " + self.name)
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.model}:streamGenerateContent?alt=sse")
        headers = {"x-goog-api-key": key, "content-type": "application/json"}
        with self.client.stream("POST", url, headers=headers, json=self.payload(turn)) as r:
            if r.status_code >= 400:
                r.read()
                raise RuntimeError(f"{self.name} answered {r.status_code}: {r.text[:300]}")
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
