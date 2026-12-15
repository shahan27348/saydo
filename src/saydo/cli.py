"""Command line for Saydo.

    saydo do "open notepad and type hello"            dry run (default)
    saydo do "search lofi on youtube" --model openai:gpt-4.1-mini --live
    saydo listen --model ollama:qwen2.5vl              speak instead of typing
    saydo demo                                          offline, no key
    saydo check                                         what works on this machine
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from saydo import __version__

KEYS = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
        "GROQ_API_KEY", "SAYDO_COMPAT_URL"]

MODEL_EXAMPLES = """\
  demo                                   offline scripted demo, no key
  openai:gpt-4.1-mini                    OPENAI_API_KEY
  anthropic:claude-sonnet-4-5            ANTHROPIC_API_KEY
  gemini:gemini-2.5-flash                GEMINI_API_KEY
  openrouter:qwen/qwen2.5-vl-72b-instruct  OPENROUTER_API_KEY
  groq:meta-llama/llama-4-scout-17b-16e-instruct  GROQ_API_KEY
  ollama:qwen2.5vl                       free, runs on your computer (ollama.com)
  lmstudio:<model>                       free, runs on your computer
  compat:<model>                         any OpenAI-compatible server (SAYDO_COMPAT_URL)"""


def _out(text: str) -> None:
    print(text, flush=True)


def _ask(action, reason: str) -> bool:
    try:
        answer = input(f"  ? {action}  ({reason}). Run it? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _deny(action, reason: str) -> bool:
    _out(f"  (dry run) would ask you first: {action} ({reason})")
    return True  # nothing real happens in a dry run, so show the full plan


def _looker(args):
    if args.blank:
        from saydo.screen import blank

        return blank
    from saydo.screen import capture

    def look():
        return capture(monitor=args.monitor, max_side=args.max_side)

    return look


def run_request(request: str, args) -> int:
    from saydo.agent import Agent, Journal
    from saydo.brains import make_brain
    from saydo.hands import DryHands, LiveHands, StopSwitch

    brain = make_brain(args.model)
    stop = None
    if args.live:
        if not args.yes:
            _out("Live mode: Saydo will move your mouse and press keys.")
            _out("Stop: press Esc twice, or slam the mouse into a screen corner.")
            try:
                if input('Type "yes" to start: ').strip().lower() != "yes":
                    _out("Not started.")
                    return 1
            except EOFError:
                return 1
        stop = StopSwitch()
        if not stop.start():
            _out("(Esc-twice brake needs pynput; the corner fail-safe is still on)")
        hands = LiveHands(stop)
        confirm = _ask
        for n in (3, 2, 1):
            _out(f"  starting in {n}...")
            time.sleep(1)
    else:
        hands = DryHands(_out)
        confirm = _deny
        _out("Dry run: nothing will be clicked or typed. Add --live to act for real.")

    journal = Journal(None if args.no_log else Path.home() / ".saydo" / "runs")
    agent = Agent(brain, hands, _looker(args), confirm, out=_out, max_rounds=args.rounds,
                  journal=journal, use_quick=not args.no_quick)
    _out(f'Saydo {__version__} - "{request}" with {brain.name}')
    try:
        result = agent.run(request)
    except RuntimeError as exc:
        _out(f"error: {exc}")
        return 2
    finally:
        if stop:
            stop.close()
    status = "done" if result.finished else ("stopped" if result.stopped else "not finished")
    _out(f"{status}: {result.steps} action(s)" + (f", {len(result.skipped)} skipped"
                                                    if result.skipped else ""))
    if journal.path:
        _out(f"log: {journal.path}")
    return 0 if result.finished else 1


def cmd_check(args) -> int:
    ok = True
    _out(f"Saydo {__version__} on {sys.platform}, Python {sys.version.split()[0]}")
    try:
        from saydo.screen import capture

        shot = capture()
        _out(f"  [ok] screen capture works ({shot.size[0]}x{shot.size[1]} sent to the model)")
    except Exception as exc:  # noqa: BLE001 - report anything plainly
        ok = False
        _out(f"  [!!] screen capture failed: {exc}")
        if sys.platform == "darwin":
            _out("       System Settings > Privacy & Security > Screen Recording: allow your terminal")
    for name, extra in (("pyautogui", "live"), ("pynput", "live"), ("sounddevice", "voice")):
        try:
            __import__(name)
            _out(f"  [ok] {name} installed")
        except Exception:  # noqa: BLE001
            _out(f'  [--] {name} missing: pip install "saydo[{extra}]"')
    found = [k for k in KEYS if os.environ.get(k)]
    _out("  keys found: " + (", ".join(found) if found else "none (use demo or ollama)"))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="saydo", description="Say what you want. Saydo clicks and types for you.",
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="Models:\n" + MODEL_EXAMPLES)
    p.add_argument("--version", action="version", version=f"saydo {__version__}")
    sub = p.add_subparsers(dest="cmd")

    def common(sp):
        sp.add_argument("--model", "-m", default=os.environ.get("SAYDO_MODEL", "demo"),
                        help="vendor:model (default: $SAYDO_MODEL or demo)")
        sp.add_argument("--live", action="store_true", help="really move the mouse and type")
        sp.add_argument("--yes", action="store_true", help="skip the live-mode start prompt")
        sp.add_argument("--rounds", type=int, default=8, help="max look-act rounds (default 8)")
        sp.add_argument("--monitor", type=int, default=1, help="which display to watch (1 = main)")
        sp.add_argument("--max-side", type=int, default=1280, help="screenshot size sent to the model")
        sp.add_argument("--no-quick", action="store_true", help="always ask the model")
        sp.add_argument("--no-log", action="store_true", help="do not write ~/.saydo/runs logs")
        sp.add_argument("--blank", action="store_true", help=argparse.SUPPRESS)

    sp = sub.add_parser("do", help="do something you describe in words")
    sp.add_argument("request", nargs="+")
    common(sp)

    sp = sub.add_parser("listen", help="speak your request")
    sp.add_argument("--seconds", type=float, default=5.0)
    sp.add_argument("--wav", help="use a WAV file instead of the microphone")
    sp.add_argument("--stt", default="groq", choices=["groq", "openai", "local"])
    sp.add_argument("--language", help="e.g. en, ur, hi, ar, fr")
    common(sp)

    sp = sub.add_parser("demo", help="offline dry run with the scripted demo brain")
    sp.add_argument("request", nargs="*")
    common(sp)

    sub.add_parser("check", help="see what works on this computer")
    sub.add_parser("models", help="list model strings")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "do":
        return run_request(" ".join(args.request), args)
    if args.cmd == "demo":
        args.model = "demo"
        args.live = False
        args.no_quick = True
        return run_request(" ".join(args.request) or "search for lofi music", args)
    if args.cmd == "listen":
        from saydo.voice import record, transcribe

        if args.wav:
            audio = Path(args.wav).read_bytes()
        else:
            _out(f"Listening for {args.seconds:g} seconds...")
            audio = record(args.seconds)
        try:
            text = transcribe(audio, args.stt, args.language)
        except RuntimeError as exc:
            _out(f"error: {exc}")
            return 2
        _out(f'You said: "{text}"')
        return run_request(text, args) if text else 1
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "models":
        _out(MODEL_EXAMPLES)
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
