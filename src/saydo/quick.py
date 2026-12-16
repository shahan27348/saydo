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

_FILLER = re.compile(
    r"^((okay|ok|so|um|uh|please|kindly|then|and|now|saydo|sadhu|sado|say do)[,.!\s]+"
    r"|(hey|hi|hello|yo)\s+\w+[,.!]\s*|(hey|hi|hello|yo)[,.!\s]+"
    r"|(can|could|would|will) you\s+)+"
    r"|[,\s]*\b(please|for me|now)\b[.!?]*$|[.!?]+$", re.I)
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


SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com", "twitter": "https://x.com", "x": "https://x.com",
    "whatsapp web": "https://web.whatsapp.com", "whatsapp": "https://web.whatsapp.com",
    "linkedin": "https://www.linkedin.com", "github": "https://github.com",
    "reddit": "https://www.reddit.com", "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com", "chatgpt": "https://chatgpt.com",
    "wikipedia": "https://www.wikipedia.org",
}
SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "google": "https://www.google.com/search?q={}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "amazon": "https://www.amazon.com/s?k={}",
    "github": "https://github.com/search?q={}",
}
_WEB = set(SITES)
_DOMAIN = re.compile(r"^(?:https?://)?([a-z0-9-]+\.)+[a-z]{2,}(/\S*)?$")
_SITE_SEARCH = [
    re.compile(r"^(?:open\s+|go to\s+)?(youtube|google|wikipedia|amazon|github)(?:\s+and)?\s+search(?:\s+for)?\s+(.+)$"),
    re.compile(r"^search(?:\s+for)?\s+(.+?)\s+on\s+(youtube|google|wikipedia|amazon|github)$"),
    re.compile(r"^(?:play)\s+(.+?)\s+on\s+(youtube)$"),
]


def open_url(url: str) -> list[Action]:
    """Open an address in the default browser: Run box on Windows, Spotlight on macOS."""
    if sys.platform.startswith("win"):
        steps = [Action("key", ("win+r",)), Action("wait", (0.5,)), Action("type", (url,))]
    elif sys.platform == "darwin":
        steps = [Action("key", ("command+space",)), Action("wait", (0.5,)),
                 Action("type", (url,)), Action("wait", (0.5,))]
    else:
        steps = [Action("key", ("alt+f2",)), Action("wait", (0.5,)),
                 Action("type", (f"xdg-open {url}",))]
    return steps + [Action("key", ("enter",)), Action("done")]
_JOINERS = re.compile(r"\b(and|then|search|find|go|to|play|in|on|with|for)\b")


def _is_app_name(name: str) -> bool:
    """'notepad' or 'visual studio code' yes; 'youtube and search lofi' or 'youtube.com' no."""
    name = name.strip().lower()
    return (0 < len(name.split()) <= 3 and "." not in name and name not in _WEB
            and not _JOINERS.search(name))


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

    from urllib.parse import quote_plus

    # Anywhere in the sentence: "... open youtube and search lofi", "... open youtube".
    sites = "|".join(sorted(map(re.escape, SITES), key=len, reverse=True))
    m = re.search(rf"\b(?:open|go to)\s+({sites})\s*(?:and\s+)?search(?:\s+for)?\s+(.+)$", text)
    if m and m.group(1) in SEARCH:
        site = m.group(1)
        query = re.sub(rf"^(?:on|in)\s+{site}\s+|\s+(?:on|in)\s+{site}$", "", m.group(2).strip())
        return open_url(SEARCH[site].format(quote_plus(query.strip())))
    m = re.search(rf"\bsearch(?:\s+for)?\s+(.+?)\s+(?:on|in)\s+({sites})$", text)
    if m and m.group(2) in SEARCH:
        return open_url(SEARCH[m.group(2)].format(quote_plus(m.group(1).strip())))
    m = re.search(rf"\b(?:open|go to)\s+({sites})$", text)
    if m:
        return open_url(SITES[m.group(1)])

    for pattern in _SITE_SEARCH:
        m = pattern.match(text)
        if m:
            a, b = m.group(1), m.group(2)
            site, query = (a, b) if a in SEARCH else (b, a)
            return open_url(SEARCH[site].format(quote_plus(query.strip())))
    target = re.sub(r"^(open|go to|launch)\s+", "", text)
    if target != text or text in SITES:
        if target in SITES:
            return open_url(SITES[target])
        if _DOMAIN.match(target):
            return open_url(target if target.startswith("http") else "https://" + target)

    m = _OPEN.match(text)
    if m and _is_app_name(m.group(1)):
        return open_app(raw.split(None, 1)[1].strip())

    return None
