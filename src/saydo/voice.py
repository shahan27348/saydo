"""Voice in: record from the microphone or read a WAV, then turn it into text.

Speech-to-text goes to an OpenAI-compatible /audio/transcriptions endpoint:
  --stt openai   (OPENAI_API_KEY, model whisper-1)
  --stt groq     (GROQ_API_KEY, model whisper-large-v3-turbo, fast and cheap)
  --stt local    (a whisper server on this machine, SAYDO_STT_URL, default
                  http://127.0.0.1:8080/v1; audio never leaves the computer)
"""

from __future__ import annotations

import io
import os
import wave

import httpx

STT = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "whisper-1"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "whisper-large-v3-turbo"),
    "local": (None, None, "whisper-1"),
}


def record(seconds: float = 5.0, rate: int = 16000) -> bytes:
    """Record mono 16-bit audio and return WAV bytes (needs saydo[voice])."""
    try:
        import sounddevice as sd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError('Microphone input needs: pip install "saydo[voice]"') from exc
    frames = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="int16")
    sd.wait()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames.tobytes())
    return buf.getvalue()


def transcribe(wav: bytes, backend: str = "groq", language: str | None = None,
               client: httpx.Client | None = None) -> str:
    if backend not in STT:
        raise ValueError(f"--stt must be one of {', '.join(STT)}")
    base, key_env, model = STT[backend]
    if backend == "local":
        base = os.environ.get("SAYDO_STT_URL", "http://127.0.0.1:8080/v1")
    headers = {}
    if key_env:
        key = os.environ.get(key_env, "")
        if not key:
            raise RuntimeError(f"Set {key_env} for --stt {backend}")
        headers["Authorization"] = f"Bearer {key}"
    data = {"model": model}
    if language:
        data["language"] = language
    client = client or httpx.Client(timeout=60)
    r = client.post(f"{base.rstrip('/')}/audio/transcriptions", headers=headers, data=data,
                    files={"file": ("speech.wav", wav, "audio/wav")})
    if r.status_code >= 400:
        raise RuntimeError(f"speech-to-text answered {r.status_code}: {r.text[:300]}")
    return r.json().get("text", "").strip()
