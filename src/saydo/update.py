"""Is there a newer Saydo? Asks GitHub for the latest release, nothing else is sent."""

from __future__ import annotations

import re

import httpx

from saydo import __version__

REPO = "shahan27348/saydo"
RELEASES = f"https://github.com/{REPO}/releases/latest"


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def newer_than(latest: str, current: str = __version__) -> bool:
    return _parts(latest) > _parts(current)


def latest(timeout: float = 4.0) -> tuple[str, str] | None:
    """(version, page) when a newer release exists, else None. Never raises."""
    try:
        r = httpx.get(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=timeout,
                      headers={"Accept": "application/vnd.github+json"})
        if r.status_code != 200:
            return None
        data = r.json()
        tag = data.get("tag_name", "")
        if tag and newer_than(tag):
            return tag.lstrip("v"), data.get("html_url") or RELEASES
    except Exception:  # noqa: BLE001
        return None
    return None
