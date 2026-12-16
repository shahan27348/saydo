"""Command line for Saydo.

    saydo do "open notepad and type hello"            dry run (default)
    saydo do "search lofi on youtube" --model openai:gpt-4.1-mini --live
    saydo listen --model ollama:qwen2.5vl              speak instead of typing
    saydo live --model groq:qwen/qwen3.8-27b           hands-free: just talk, no key to hold
    saydo bench                                         how fast capture and the model are
    saydo notes                                         your per-app notes file
    saydo demo                                          offline, no key
    saydo check                                         what works on this machine
    saydo app                                           the desktop app with push to talk
    saydo mcp                                           MCP server for other agents
    saydo replay                                        timings of the last run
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
  groq:qwen/qwen3.8-27b                  GROQ_API_KEY (fast, free tier)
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


def run_request(request: str, args, confirmed: bool = False) -> int:
    from saydo.agent import Agent, Journal
    from saydo.brains import Decider, make_brain
    from saydo.notes import current_notes
    from saydo.hands import DryHands, GuideHands, LiveHands, StopSwitch
    from saydo.speak import Speaker

    brain = make_brain(args.model)
    stop = None
    if args.guide:
        hands = GuideHands(_out)
        confirm = _deny
        _out("Guide mode: Saydo points and explains. It never clicks or types.")
    elif args.live:
        if not (args.yes or confirmed):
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
        hands = LiveHands(stop, out=_out, watch_user=not args.no_takeover,
                          return_mouse=args.give_back)
        confirm = _ask
        if not confirmed:
            for n in (3, 2, 1):
                _out(f"  starting in {n}...")
                time.sleep(1)
    else:
        hands = DryHands(_out)
        confirm = _deny
        _out("Dry run: nothing will be clicked or typed. Add --live to act for real.")

    journal = Journal(None if args.no_log else Path.home() / ".saydo" / "runs")
    speaker = Speaker(args.speak)
    fast = make_brain(args.fast_model) if args.fast_model else brain
    agent = Agent(brain, hands, _looker(args), confirm, out=_out, max_rounds=args.rounds,
                  journal=journal, use_quick=not args.no_quick, say=speaker.say,
                  grid=not args.no_grid, decider=Decider(fast) if fast.name != "demo" else None,
                  notes=(lambda: "") if args.blank else current_notes)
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


def cmd_live(args) -> int:
    """Hands-free: keep listening; act on what is said to Saydo."""
    from saydo.brains import Decider, make_brain
    from saydo.voice import Listener, is_silent, looks_like_noise, transcribe

    checker = Decider(make_brain(args.fast_model or args.model))
    busy = {"on": False}

    def heard(wav: bytes) -> None:
        if busy["on"] or is_silent(wav):
            return
        try:
            text = transcribe(wav, args.stt, args.language)
        except RuntimeError as exc:
            _out(f"voice: {exc}")
            return
        if looks_like_noise(text):
            return
        if not addressed_to_saydo(text, checker):
            _out(f'  (not for me) "{text}"')
            return
        _out(f'You said: "{text}"')
        busy["on"] = listener.paused = True
        try:
            run_request(text, args, confirmed=True)
        finally:
            busy["on"] = listener.paused = False
            _out("Listening...")

    if args.live and not args.yes:
        _out("Hands-free Drive mode: Saydo acts on what you say, without asking each time.")
        try:
            if input('Type "yes" to start: ').strip().lower() != "yes":
                return 1
        except EOFError:
            return 1
    listener = Listener(heard)
    try:
        listener.start()
    except RuntimeError as exc:
        _out(f"mic: {exc}")
        return 2
    _out('Listening... say "Saydo, ..." and what you want. Ctrl+C to quit.')
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        listener.stop()
    return 0


WAKE_WORDS = ("saydo", "say do", "sadhu", "sado", "sedo", "saido", "sai do")


def addressed_to_saydo(text: str, checker=None) -> bool:
    """A wake word always counts; without one, a quick yes/no model decides."""
    lowered = text.lower()
    if any(w in lowered for w in WAKE_WORDS):
        return True
    from saydo import quick

    if quick.match(text):
        return True
    if checker is None:
        return False
    try:
        return checker.for_me(text)[0]
    except Exception:  # noqa: BLE001 - when unsure, do nothing
        return False


def cmd_bench(args) -> int:
    """Time each part of one look-and-think round."""
    from saydo.brains import Turn, make_brain
    from saydo.screen import capture

    t0 = time.perf_counter()
    shot = capture(monitor=args.monitor, max_side=args.max_side)
    t1 = time.perf_counter()
    shot.grid = True
    data = shot.jpeg_b64()
    t2 = time.perf_counter()
    _out(f"capture   {1000 * (t1 - t0):7.0f} ms  ({shot.size[0]}x{shot.size[1]})")
    _out(f"encode    {1000 * (t2 - t1):7.0f} ms  ({len(data) * 3 // 4 // 1024} KB jpeg)")
    if args.model == "demo":
        _out("model     (pass --model to time a real model)")
        return 0
    brain = make_brain(args.model)
    turn = Turn("Where is the clock? Answer with one point action.", [], shot, mode="guide")
    first = None
    text = ""
    t3 = time.perf_counter()
    try:
        for chunk in brain.stream(turn):
            if first is None:
                first = time.perf_counter()
            text += chunk
    except RuntimeError as exc:
        _out(f"model     error: {exc}")
        return 2
    t4 = time.perf_counter()
    _out(f"1st word  {1000 * ((first or t4) - t3):7.0f} ms  ({brain.name})")
    _out(f"answer    {1000 * (t4 - t3):7.0f} ms  {text.strip().splitlines()[0][:60] if text.strip() else ''}")
    return 0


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


def cmd_replay(args) -> int:
    import json

    from saydo.config import HOME

    if args.file:
        path = Path(args.file)
    else:
        runs = sorted((HOME / "runs").glob("*.jsonl"))
        if not runs:
            _out("No runs yet. Logs are written to ~/.saydo/runs/")
            return 1
        path = runs[-1]
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not events:
        _out("empty log")
        return 1
    t0 = events[0]["t"]
    _out(f"{path.name}")
    _out(f"{'time':>8}  {'event':<7} detail")
    for e in events:
        kind = e.get("kind", "?")
        if kind == "start":
            detail = f'"{e.get("request")}" with {e.get("brain")}' + ("  LIVE" if e.get("live") else "")
        elif kind == "action":
            detail = f'{e.get("action")}  [{e.get("verdict")}]' + (f'  {e["reason"]}' if e.get("reason") else "")
        elif kind == "round":
            detail = f'round {e.get("n")} took {e.get("seconds")} s'
        else:
            detail = ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("kind", "t"))
        _out(f"{e['t'] - t0:8.2f}  {kind:<7} {detail}")
    return 0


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
        sp.add_argument("--guide", action="store_true", help="only point and explain, never act")
        sp.add_argument("--speak", action="store_true", help="speak notes aloud on this computer")
        sp.add_argument("--yes", action="store_true", help="skip the live-mode start prompt")
        sp.add_argument("--rounds", type=int, default=8, help="max look-act rounds (default 8)")
        sp.add_argument("--monitor", type=int, default=1, help="which display to watch (1 = main)")
        sp.add_argument("--max-side", type=int, default=1280, help="screenshot size sent to the model")
        sp.add_argument("--no-quick", action="store_true", help="always ask the model")
        sp.add_argument("--no-log", action="store_true", help="do not write ~/.saydo/runs logs")
        sp.add_argument("--fast-model", default=os.environ.get("SAYDO_FAST_MODEL", ""),
                        help="small model for yes/no checks (default: the main model)")
        sp.add_argument("--no-grid", action="store_true", help="send the screenshot without a grid")
        sp.add_argument("--no-takeover", action="store_true",
                        help="keep going even when you move the mouse")
        sp.add_argument("--give-back", action="store_true",
                        help="put the mouse back where it was when Saydo finishes")
        sp.add_argument("--blank", action="store_true", help=argparse.SUPPRESS)

    sp = sub.add_parser("do", help="do something you describe in words")
    sp.add_argument("request", nargs="+")
    common(sp)

    sp = sub.add_parser("listen", help="speak your request")
    sp.add_argument("--seconds", type=float, default=5.0)
    sp.add_argument("--wav", help="use a WAV file instead of the microphone")
    sp.add_argument("--stt", default="groq", choices=["groq", "openai", "local", "offline"])
    sp.add_argument("--language", help="e.g. en, ur, hi, ar, fr")
    common(sp)

    sp = sub.add_parser("live", help="hands-free: keep listening and act on what you say")
    sp.add_argument("--stt", default="groq", choices=["groq", "openai", "local", "offline"])
    sp.add_argument("--language", help="e.g. en, ur, hi, ar, fr")
    common(sp)

    sp = sub.add_parser("bench", help="time screen capture and the model")
    common(sp)

    sub.add_parser("notes", help="create or show your per-app notes file")

    sp = sub.add_parser("demo", help="offline dry run with the scripted demo brain")
    sp.add_argument("request", nargs="*")
    common(sp)

    sub.add_parser("check", help="see what works on this computer")
    sub.add_parser("app", help="open the desktop app (push to talk, on-screen companion)")
    sub.add_parser("mcp", help="run as an MCP server over stdio for other agents")
    sp = sub.add_parser("replay", help="show what happened in a run, with timings")
    sp.add_argument("file", nargs="?", help="a .jsonl log (default: the latest)")
    sub.add_parser("models", help="list model strings")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:  # Urdu, Hindi or emoji must never crash an old Windows console
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    from saydo.config import load_keys

    load_keys()  # keys saved in the app's Settings work here too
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
        from saydo.voice import is_silent

        if is_silent(audio):
            _out("No sound reached the microphone. Check it is not muted and that apps may use it.")
            return 1
        try:
            text = transcribe(audio, args.stt, args.language)
        except RuntimeError as exc:
            _out(f"error: {exc}")
            return 2
        _out(f'You said: "{text}"')
        return run_request(text, args) if text else 1
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "live":
        return cmd_live(args)
    if args.cmd == "bench":
        return cmd_bench(args)
    if args.cmd == "notes":
        from saydo.notes import active_window, current_notes, ensure_file

        _out(f"notes file: {ensure_file()}")
        _out(f'window in front: "{active_window()}"')
        _out("notes used for it:\n" + (current_notes() or "(none)"))
        return 0
    if args.cmd == "app":
        from saydo.app import main as app_main

        return app_main()
    if args.cmd == "mcp":
        from saydo.mcp_server import main as mcp_main

        return mcp_main()
    if args.cmd == "replay":
        return cmd_replay(args)
    if args.cmd == "models":
        _out(MODEL_EXAMPLES)
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
