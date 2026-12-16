"""Voice in: record from the microphone or read a WAV, then turn it into text.

Speech-to-text backends (--stt, or Settings > Voice in the app):
  groq     GROQ_API_KEY, whisper-large-v3-turbo: fast and cheap
  openai   OPENAI_API_KEY, whisper-1
  local    a Whisper server on THIS computer (SAYDO_STT_URL, default
           http://127.0.0.1:8080/v1). Only loopback addresses are accepted,
           so audio cannot leave the machine by mistake.
  offline  on-device with faster-whisper (pip install "saydo[offline-voice]").
           No server, no network after the model is downloaded once.
"""

from __future__ import annotations

import io
import ipaddress
import os
import threading
import wave
from urllib.parse import urlsplit

import httpx

RATE = 16000
STT = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "whisper-1"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "whisper-large-v3-turbo"),
    "local": (None, None, "whisper-1"),
    "offline": (None, None, None),
}


def to_wav(pcm16: bytes, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm16)
    return buf.getvalue()


def _sounddevice():
    try:
        import sounddevice as sd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError('Microphone input needs: pip install "saydo[voice]"') from exc
    return sd


def record(seconds: float = 5.0, rate: int = RATE) -> bytes:
    """Record a fixed number of seconds and return WAV bytes."""
    sd = _sounddevice()
    frames = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="int16")
    sd.wait()
    return to_wav(frames.tobytes(), rate)


def input_devices() -> list[str]:
    """Names of the microphones on this computer (one per name)."""
    try:
        sd = _sounddevice()
        names = []
        for d in sd.query_devices():
            if d["max_input_channels"] > 0 and d["name"] not in names:
                names.append(d["name"])
        return names
    except Exception:  # noqa: BLE001
        return []


def peak(wav: bytes) -> int:
    """Loudest sample in a 16-bit WAV."""
    import array

    with wave.open(io.BytesIO(wav)) as w:
        samples = array.array("h", w.readframes(w.getnframes()))
    return max((abs(s) for s in samples), default=0)


def is_silent(wav: bytes, threshold: int = 200) -> bool:
    """True when nothing reached the mic: a muted or blocked mic gives near-zero samples.
    Whisper turns silence into phrases like "Thank you.", so silence is never sent."""
    return peak(wav) < threshold


class Recorder:
    """Push to talk: start() when the key goes down, stop() when it comes up."""

    def __init__(self, rate: int = RATE, device: str | None = None):
        self.rate = rate
        self.device = device
        self._chunks: list[bytes] = []
        self._stream = None
        self._lock = threading.Lock()

    def _device_index(self, sd) -> int | None:
        """The same mic is listed once per Windows audio API; take the first match."""
        if not self.device:
            return None
        for i, d in enumerate(sd.query_devices()):
            if d["name"] == self.device and d["max_input_channels"] > 0:
                return i
        return None

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream is not None:
            return
        sd = _sounddevice()
        self._chunks = []
        device = self._device_index(sd)

        def callback(indata, frames, time_info, status):
            with self._lock:
                self._chunks.append(bytes(indata))

        # Bluetooth headsets often only run at 8 kHz: fall back to the mic's own rate.
        info = sd.query_devices(device if device is not None else sd.default.device[0])
        for rate in (self.rate, int(info["default_samplerate"])):
            try:
                self._stream = sd.RawInputStream(samplerate=rate, channels=1, dtype="int16",
                                                 callback=callback, device=device)
                self._stream.start()
                self._native_rate = rate
                return
            except Exception:  # noqa: BLE001 - try the next rate
                self._stream = None
        raise RuntimeError(f"Could not open the microphone {info['name']!r}")

    def stop(self) -> bytes:
        stream, self._stream = self._stream, None
        if stream is None:
            return b""
        stream.stop()
        stream.close()
        with self._lock:
            pcm = b"".join(self._chunks)
        rate = getattr(self, "_native_rate", self.rate)
        if len(pcm) < rate * 2 * 0.25:  # under a quarter second: a slip of the finger
            return b""
        if rate != self.rate:
            pcm = resample(pcm, rate, self.rate)
        return to_wav(pcm, self.rate)


def resample(pcm16: bytes, src: int, dst: int) -> bytes:
    import numpy as np

    x = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32)
    n = int(len(x) * dst / src)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return y.astype(np.int16).tobytes()


def friendly_name(name: str) -> str:
    """'Headset (@System32\\...;(AIRBUD 425 ENC QUAD MIC))' -> 'Headset: AIRBUD 425 ENC QUAD MIC'."""
    import re

    m = re.search(r";\(([^()]+)\)\)?\s*$", name)
    if "@System32" in name and m:
        return f"Headset: {m.group(1).strip()}"
    return name.strip()


def is_loopback_url(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


_offline_model = None


def _transcribe_offline(wav: bytes, language: str | None) -> str:
    global _offline_model
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError('On-device voice needs: pip install "saydo[offline-voice]"') from exc
    if _offline_model is None:
        size = os.environ.get("SAYDO_WHISPER_MODEL", "base")
        _offline_model = WhisperModel(size, device="cpu", compute_type="int8")
    segments, _ = _offline_model.transcribe(io.BytesIO(wav), language=language or None)
    return " ".join(s.text.strip() for s in segments).strip()


def transcribe(wav: bytes, backend: str = "groq", language: str | None = None,
               client: httpx.Client | None = None) -> str:
    if backend not in STT:
        raise ValueError(f"--stt must be one of {', '.join(STT)}")
    if backend == "offline":
        return _transcribe_offline(wav, language)
    base, key_env, model = STT[backend]
    if backend == "local":
        base = os.environ.get("SAYDO_STT_URL", "http://127.0.0.1:8080/v1")
        if not is_loopback_url(base):
            raise RuntimeError("--stt local only talks to this computer (127.0.0.1 or localhost)")
    headers = {}
    if key_env:
        key = os.environ.get(key_env, "")
        if not key:
            raise RuntimeError(f"Set {key_env} for --stt {backend}")
        headers["Authorization"] = f"Bearer {key}"
    data = {"model": model}
    if language:
        data["language"] = language
    client = client or httpx.Client(timeout=60, follow_redirects=False)
    r = client.post(f"{base.rstrip('/')}/audio/transcriptions", headers=headers, data=data,
                    files={"file": ("speech.wav", wav, "audio/wav")})
    if r.status_code >= 400:
        raise RuntimeError(f"speech-to-text answered {r.status_code}: {r.text[:300]}")
    return r.json().get("text", "").strip()
