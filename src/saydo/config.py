"""Settings: one small JSON file in ~/.saydo/settings.json, keys in the OS keychain.

API keys are never written to the settings file. The desktop app stores them
in the system keychain (Windows Credential Manager, macOS Keychain, Secret
Service on Linux) through `keyring` when it is installed; otherwise keys come
from environment variables only.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

HOME = Path(os.environ.get("SAYDO_HOME", Path.home() / ".saydo"))
SETTINGS = HOME / "settings.json"
KEYRING_SERVICE = "saydo"
KEY_NAMES = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
             "GROQ_API_KEY"]
MODES = ("dry", "drive", "guide")


@dataclass
class Settings:
    model: str = "demo"
    mode: str = "dry"              # dry | drive | guide
    stt: str = "groq"              # groq | openai | local | offline
    language: str = ""             # "" = auto
    speak_replies: bool = False
    talk_hotkey: str = "ctrl+space"
    rounds: int = 8
    monitor: int = 1
    companion: bool = True
    mic: str = ""                  # input device name, "" = system default
    fast_model: str = ""           # small model for yes/no checks; "" = the main model
    grid: bool = True              # numbered grid on screenshots, for exact clicks
    takeover: bool = True          # moving the mouse yourself stops Drive mode
    give_back: bool = False        # put the mouse back where it was after a run
    live: bool = False             # hands-free listening (Live mode)
    check_updates: bool = True

    @classmethod
    def load(cls, path: Path = SETTINGS) -> "Settings":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in data.items() if k in known})
        if settings.mode not in MODES:
            settings.mode = "dry"
        return settings

    def save(self, path: Path = SETTINGS) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def _keyring():
    try:
        import keyring

        return keyring
    except Exception:  # noqa: BLE001 - no keyring backend is fine
        return None


def load_keys() -> list[str]:
    """Copy keys from the keychain into this process's environment. Returns names found."""
    kr = _keyring()
    found = []
    for name in KEY_NAMES:
        if os.environ.get(name):
            found.append(name)
            continue
        if kr:
            try:
                value = kr.get_password(KEYRING_SERVICE, name)
            except Exception:  # noqa: BLE001
                value = None
            if value:
                os.environ[name] = value
                found.append(name)
    return found


def save_key(name: str, value: str) -> bool:
    """Store a key in the keychain and in this process. False if no keychain is available."""
    if name not in KEY_NAMES:
        raise ValueError(f"unknown key name {name}")
    os.environ[name] = value
    kr = _keyring()
    if not kr:
        return False
    try:
        if value:
            kr.set_password(KEYRING_SERVICE, name, value)
        else:
            kr.delete_password(KEYRING_SERVICE, name)
    except Exception:  # noqa: BLE001
        return False
    return True
