"""Spoken replies, on this computer, with no key and no network.

Uses the system voice through pyttsx3 (SAPI5 on Windows, NSSpeechSynthesizer
on macOS, eSpeak on Linux). Off by default. `Speaker.stop()` cuts it at once.
"""

from __future__ import annotations

import queue
import threading


class Speaker:
    def __init__(self, enabled: bool = False):
        self.enabled = enabled
        self._q: queue.Queue[str | None] = queue.Queue()
        self._engine = None
        self._thread: threading.Thread | None = None
        self._speaking = False
        self._quiet_since = 0.0

    @property
    def busy(self) -> bool:
        """True while talking, with words waiting, or just after: Live mode must not hear it."""
        import time

        return self._speaking or not self._q.empty() or time.monotonic() - self._quiet_since < 0.7

    def say(self, text: str, force: bool = False) -> None:
        if not (self.enabled or force) or not text.strip():
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        self._q.put(text)

    def stop(self) -> None:
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:  # noqa: BLE001
                pass

    def _loop(self) -> None:
        try:
            import pyttsx3
        except ImportError:
            return
        try:
            self._engine = pyttsx3.init()
        except Exception:  # noqa: BLE001 - no voice on this system
            return
        while True:
            text = self._q.get()
            if text is None:
                return
            self._speaking = True
            try:
                self._engine.say(text)
                self._engine.runAndWait()
            except Exception:  # noqa: BLE001
                pass
            finally:
                import time

                self._speaking = False
                self._quiet_since = time.monotonic()
