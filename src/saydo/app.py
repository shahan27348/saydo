"""Saydo desktop app: a small always-on-top panel, push to talk, and an
on-screen companion that shows where Saydo is about to act.

    saydo app        (or the "Saydo" shortcut after installing the build)

Hold the talk shortcut (Ctrl+Space by default), say what you want, let go.
Esc twice stops everything. Works on Windows, macOS and Linux with one code base.
"""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from saydo import __version__
from saydo.config import KEY_NAMES, SETTINGS, Settings, load_keys, save_key

BG, PANEL, INK, MUTED, LIME, LINE = "#0e0e0c", "#171714", "#f2efe6", "#9a968a", "#c6f432", "#2b2a25"
KEY_COLOR = "#ff00fe"  # becomes see-through on Windows
MODE_LABELS = {"dry": "Dry run", "drive": "Drive", "guide": "Guide"}
MODE_HELP = {
    "dry": "Shows what it would do. Touches nothing.",
    "drive": "Moves your mouse and types. Esc twice stops.",
    "guide": "Points and explains. You do the clicking.",
}
MODEL_CHOICES = [
    "demo", "openai:gpt-4.1-mini", "anthropic:claude-sonnet-4-5", "gemini:gemini-2.5-flash",
    "openrouter:qwen/qwen2.5-vl-72b-instruct", "groq:qwen/qwen3.8-27b",
    "ollama:qwen2.5vl", "lmstudio:local-model",
]
WINDOWS = sys.platform.startswith("win")
MAC = sys.platform == "darwin"


def make_dpi_aware() -> None:
    """Make Tk, mss and pyautogui agree on real pixels on scaled Windows displays."""
    if WINDOWS:
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:  # noqa: BLE001
                pass


def hide_from_capture(window: tk.Misc) -> None:
    """Windows 10 2004+: keep Saydo's own windows out of its screenshots."""
    if not WINDOWS:
        return
    try:
        import ctypes

        window.update_idletasks()
        hwnd = int(window.wm_frame(), 16)
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)  # WDA_EXCLUDEFROMCAPTURE
    except Exception:  # noqa: BLE001
        pass


def click_through(window: tk.Misc) -> None:
    if not WINDOWS:
        return
    try:
        import ctypes

        window.update_idletasks()
        hwnd = int(window.wm_frame(), 16)
        GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = -20, 0x80000, 0x20, 0x80
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW)
    except Exception:  # noqa: BLE001
        pass


class CompanionWindow:
    """A lime ring with a label that lands where Saydo is about to act."""

    def __init__(self, root: tk.Tk):
        self.k = max(1.0, root.winfo_fpixels("1i") / 96)  # HiDPI scale
        self.R = round(16 * self.k)
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        bg = KEY_COLOR
        if WINDOWS:
            self.win.attributes("-transparentcolor", KEY_COLOR)
        elif MAC:
            try:
                self.win.attributes("-transparent", True)
                bg = "systemTransparent"
            except tk.TclError:
                pass
        self.win.configure(bg=bg)
        self.canvas = tk.Canvas(self.win, width=4 * self.R, height=4 * self.R, bg=bg,
                                highlightthickness=0)
        self.canvas.pack()
        r, w, p = self.R, max(3, round(3 * self.k)), 4
        self.canvas.create_oval(p, p, p + 2 * r, p + 2 * r, outline=LIME, width=w)
        d = max(3, round(3 * self.k))
        self.canvas.create_oval(p + r - d, p + r - d, p + r + d, p + r + d, fill=LIME, outline=LIME)
        self.label_bg = self.canvas.create_rectangle(0, 0, 0, 0, fill=BG, outline=LIME)
        self.label = self.canvas.create_text(2 * r + 2 * p + 6, 2 * r + p, anchor="nw", fill=INK,
                                             font=("Consolas" if WINDOWS else "Menlo", 11))
        self.win.withdraw()
        click_through(self.win)
        hide_from_capture(self.win)

    def show(self, x: int, y: int, label: str = "") -> None:
        r, p = self.R, 4
        self.canvas.itemconfigure(self.label, text=label[:48])
        width, height = 2 * r + 2 * p, 2 * r + 2 * p
        if label:
            x0, y0, x1, y1 = self.canvas.bbox(self.label)
            pad = round(5 * self.k)
            self.canvas.coords(self.label_bg, x0 - pad, y0 - pad // 2, x1 + pad, y1 + pad // 2)
            width, height = x1 + pad + 2, y1 + pad
        else:
            self.canvas.coords(self.label_bg, 0, 0, 0, 0)
        self.canvas.configure(width=width, height=height)
        self.win.geometry(f"{int(width)}x{int(height)}+{int(x) - r - p}+{int(y) - r - p}")
        self.win.deiconify()
        self.win.lift()

    def hide(self) -> None:
        self.win.withdraw()


class DrawLayer:
    """A see-through, click-through sheet over the whole screen for Guide drawings:
    arrows and rings. Hidden from screenshots, cleared after a few seconds."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.k = max(1.0, root.winfo_fpixels("1i") / 96)
        self.ok = WINDOWS or MAC
        self._clear_job = None
        if not self.ok:
            return
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        bg = KEY_COLOR
        if WINDOWS:
            self.win.attributes("-transparentcolor", KEY_COLOR)
        else:
            try:
                self.win.attributes("-transparent", True)
                bg = "systemTransparent"
            except tk.TclError:
                self.ok = False
        self.canvas = tk.Canvas(self.win, bg=bg, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.win.withdraw()
        click_through(self.win)
        hide_from_capture(self.win)

    def draw(self, kind: str, points: tuple, label: str = "") -> bool:
        if not self.ok:
            return False
        import ctypes

        # Cover the whole virtual desktop (all monitors).
        if WINDOWS:
            gm = ctypes.windll.user32.GetSystemMetrics
            left, top, width, height = gm(76), gm(77), gm(78), gm(79)
        else:
            left, top = 0, 0
            width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.win.geometry(f"{width}x{height}+{left}+{top}")
        c, w = self.canvas, max(4, round(4 * self.k))
        font = ("Consolas" if WINDOWS else "Menlo", 12, "bold")
        if kind == "arrow":
            x1, y1, x2, y2 = (v - o for v, o in zip(points, (left, top, left, top)))
            c.create_line(x1, y1, x2, y2, fill=LIME, width=w, arrow="last",
                          arrowshape=(6 * w, 7 * w, 3 * w), capstyle="round")
            tx, ty = x1, y1
        else:
            x, y, r = points[0] - left, points[1] - top, points[2]
            c.create_oval(x - r, y - r, x + r, y + r, outline=LIME, width=w)
            tx, ty = x + r + 8, y - r
        if label:
            text = c.create_text(tx + 10, ty - 10, text=label[:60], anchor="sw", fill=INK, font=font)
            x0, y0, x1b, y1b = c.bbox(text)
            box = c.create_rectangle(x0 - 6, y0 - 3, x1b + 6, y1b + 3, fill=BG, outline=LIME)
            c.tag_raise(text, box)
        self.win.deiconify()
        self.win.lift()
        if self._clear_job:
            self.root.after_cancel(self._clear_job)
        self._clear_job = self.root.after(7000, self.clear)
        return True

    def clear(self) -> None:
        self._clear_job = None
        if self.ok:
            self.canvas.delete("all")
            self.win.withdraw()


class UiCompanion:
    """Thread-safe front for CompanionWindow: the agent runs on a worker thread."""

    def __init__(self, app: "SaydoApp"):
        self.app = app

    def show(self, x, y, label=""):
        if self.app.settings.companion:
            self.app.call_ui(lambda: self.app.companion.show(x, y, label))

    def hide(self):
        self.app.call_ui(self.app.companion.hide)

    def draw(self, kind, points, label=""):
        if not self.app.settings.companion:
            return
        if not self.app.call_ui(lambda: self.app.draw_layer.draw(kind, points, label)):
            # No see-through sheet on this system: mark the target instead.
            x, y = points[2:4] if kind == "arrow" else points[:2]
            self.show(x, y, label)


def parse_hotkey(text: str):
    """'ctrl+space' -> (modifier names, main key name)."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    mods = {p for p in parts[:-1]}
    return mods, (parts[-1] if parts else "space")


def claim_single_instance():
    """Only one Saydo may listen to the mic and drive the mouse. Returns a held socket,
    or None when another Saydo is already open."""
    import socket

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if WINDOWS:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        s.bind(("127.0.0.1", 47831))
        s.listen(1)
    except OSError:
        s.close()
        return None
    return s


class SaydoApp:
    def __init__(self):
        make_dpi_aware()
        self.settings = Settings.load()
        self.first_run = not SETTINGS.exists()
        load_keys()
        self.root = tk.Tk()
        self.root.title("Saydo")
        try:
            from pathlib import Path

            self._icon = tk.PhotoImage(file=str(Path(__file__).with_name("assets") / "icon.png"))
            self.root.iconphoto(True, self._icon)
        except tk.TclError:
            pass
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.ui_queue: queue.Queue = queue.Queue()
        self.companion = CompanionWindow(self.root)
        self.draw_layer = DrawLayer(self.root)
        self.listener = None
        self.session = None
        self.update_url = None
        self.ui_companion = UiCompanion(self)
        self.busy = False
        self.drive_ok = False
        self.last_quick = None
        self.held: set[str] = set()
        self.talking = False

        from saydo.hands import StopSwitch
        from saydo.speak import Speaker
        from saydo.voice import Recorder

        self.stop = StopSwitch()
        self.speaker = Speaker(self.settings.speak_replies)
        self.recorder = Recorder(device=self.settings.mic or None)
        self._build()
        hide_from_capture(self.root)
        self._place()
        self._start_keys()
        self.root.after(40, self._pump)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        if self.settings.live:
            self.root.after(500, lambda: self.toggle_live(force=True))
        if self.settings.check_updates:
            threading.Thread(target=self._check_update, daemon=True).start()
        if self.first_run:
            self.log("Welcome. Start in Dry run: Saydo shows what it would do and touches nothing.")
            self.log("What leaves your computer: a screenshot and your request go to the model you pick. "
                     "With ollama or lmstudio nothing leaves this machine.")
            self.settings.save()

    # ---- threading helpers -------------------------------------------------
    def call_ui(self, fn, wait: bool = True, timeout: float = 2.0):
        if threading.current_thread() is threading.main_thread():
            return fn()
        done = threading.Event()
        box = {}

        def run():
            try:
                box["v"] = fn()
            finally:
                done.set()

        self.ui_queue.put(run)
        if wait:
            done.wait(timeout)
        return box.get("v")

    def _pump(self):
        try:
            while True:
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(30, self._pump)

    # ---- layout -------------------------------------------------------------
    def _build(self):
        mono = ("Consolas", 10) if WINDOWS else ("Menlo", 11)
        sans = ("Segoe UI", 10) if WINDOWS else ("Helvetica", 12)
        pad = {"padx": 12}

        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", pady=(10, 6), **pad)
        tk.Label(top, text="▍", fg=LIME, bg=BG, font=(mono[0], 14, "bold")).pack(side="left")
        tk.Label(top, text="saydo", fg=INK, bg=BG, font=(mono[0], 14, "bold")).pack(side="left")
        self.status = tk.Label(top, text="ready", fg=MUTED, bg=BG, font=mono)
        self.status.pack(side="right")

        modes = tk.Frame(self.root, bg=BG)
        modes.pack(fill="x", **pad)
        self.mode_buttons = {}
        for key, label in MODE_LABELS.items():
            b = tk.Label(modes, text=label, font=mono, padx=10, pady=5, cursor="hand2",
                         highlightthickness=1)
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-1>", lambda e, k=key: self.set_mode(k))
            self.mode_buttons[key] = b
        self.mode_help = tk.Label(self.root, fg=MUTED, bg=BG, font=sans, anchor="w")
        self.mode_help.pack(fill="x", pady=(4, 8), **pad)

        row = tk.Frame(self.root, bg=BG)
        row.pack(fill="x", **pad)
        self.entry = tk.Entry(row, bg=PANEL, fg=INK, insertbackground=LIME, relief="flat",
                              font=sans, highlightthickness=1, highlightbackground=LINE,
                              highlightcolor=LIME, width=34)
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.entry.bind("<Return>", lambda e: self.submit())
        tk.Button(row, text="Go", command=self.submit, bg=LIME, fg=BG, relief="flat",
                  font=(mono[0], mono[1], "bold"), activebackground=INK, padx=12).pack(side="left", padx=(6, 0))

        self.talk = tk.Label(self.root, text=self._talk_text(), bg=PANEL, fg=INK, font=mono,
                             pady=9, cursor="hand2", highlightthickness=1, highlightbackground=LINE)
        self.talk.pack(fill="x", pady=8, **pad)
        self.talk.bind("<ButtonPress-1>", lambda e: self.talk_down())
        self.talk.bind("<ButtonRelease-1>", lambda e: self.talk_up())
        self.live_btn = tk.Label(self.root, font=mono, pady=6, cursor="hand2",
                                 highlightthickness=1)
        self.live_btn.pack(fill="x", pady=(0, 8), **pad)
        self.live_btn.bind("<Button-1>", lambda e: self.toggle_live())

        self.logbox = tk.Text(self.root, height=11, width=52, bg="#080807", fg="#cfcbbf",
                              font=mono, relief="flat", wrap="word", state="disabled",
                              highlightthickness=1, highlightbackground=LINE)
        self.logbox.pack(fill="both", **pad)

        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(fill="x", pady=10, **pad)
        tk.Button(bottom, text="Stop  (Esc Esc)", command=self.stop_now, bg=BG, fg=INK,
                  relief="flat", font=mono, highlightthickness=1, activebackground=PANEL).pack(side="left")
        tk.Button(bottom, text="Settings", command=self.open_settings, bg=BG, fg=MUTED,
                  relief="flat", font=mono, activebackground=PANEL).pack(side="right")
        self.model_label = tk.Label(bottom, text=self.settings.model, fg=MUTED, bg=BG, font=mono)
        self.model_label.pack(side="right", padx=8)
        self.update_label = tk.Label(self.root, text="", fg=BG, bg=LIME, font=mono, cursor="hand2")
        self.update_label.bind("<Button-1>", lambda e: self.open_update())
        self.set_mode(self.settings.mode, ask=False)
        self._paint_live()

    def _place(self):
        self.root.update_idletasks()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"+{sw - w - 24}+{sh - h - 72}")

    def _talk_text(self) -> str:
        return f"🎙  Hold to talk  ·  {self.settings.talk_hotkey}"

    def set_mode(self, mode: str, ask: bool = True):
        if mode == "drive" and ask and not self.drive_ok:
            if not messagebox.askyesno(
                    "Drive mode", "In Drive mode Saydo moves your mouse and types.\n\n"
                    "It asks before anything that sends, pays or deletes.\n"
                    "Stop at any time: press Esc twice, or push the mouse into a screen corner.\n\n"
                    "Turn on Drive mode?", parent=self.root):
                return
            self.drive_ok = True
        self.settings.mode = mode
        self.settings.save()
        for key, b in self.mode_buttons.items():
            on = key == mode
            b.configure(bg=LIME if on else BG, fg=BG if on else INK,
                        highlightbackground=LIME if on else LINE)
        self.mode_help.configure(text=MODE_HELP[mode])

    # ---- log / status ------------------------------------------------------
    def log(self, text: str):
        def write():
            self.logbox.configure(state="normal")
            self.logbox.insert("end", text + "\n")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self.call_ui(write, wait=False)

    def set_status(self, text: str, color: str = MUTED):
        self.call_ui(lambda: self.status.configure(text=text, fg=color), wait=False)

    # ---- talking -----------------------------------------------------------
    def talk_down(self):
        if self.busy or self.talking:
            return
        self.speaker.stop()
        try:
            self.recorder.start()
        except RuntimeError as exc:
            self.log(f"mic: {exc}")
            return
        self.talking = True
        self.talk.configure(bg=LIME, fg=BG, text="● Listening… let go when done")
        self.set_status("listening", LIME)

    def talk_up(self):
        if not self.talking:
            return
        self.talking = False
        self.talk.configure(bg=PANEL, fg=INK, text=self._talk_text())
        wav = self.recorder.stop()
        if not wav:
            self.set_status("ready")
            return
        self.set_status("hearing", LIME)
        threading.Thread(target=self._hear_then_run, args=(wav,), daemon=True).start()

    def _hear_then_run(self, wav: bytes):
        from saydo.voice import is_silent, transcribe

        if is_silent(wav):
            self.log("mic: no sound came in. Check that the mic is not muted, that "
                     "Windows Settings > Privacy > Microphone allows desktop apps, "
                     "and pick your mic in Settings > Microphone.")
            self.set_status("ready")
            return

        try:
            text = transcribe(wav, self.settings.stt, self.settings.language or None)
        except Exception as exc:  # noqa: BLE001
            self.log(f"voice: {exc}")
            self.set_status("ready")
            return
        if not text:
            self.log("(heard nothing)")
            self.set_status("ready")
            return
        self.log(f'you: "{text}"')
        self.call_ui(lambda: self.start_run(text), wait=False)

    # ---- Live mode (hands-free) ----------------------------------------------
    def _paint_live(self):
        on = bool(self.listener)
        self.live_btn.configure(
            text="◉  Live session: talk to Saydo  ·  click to end" if on
            else "○  Start a live session  ·  talk, Saydo talks back",
            bg=LIME if on else BG, fg=BG if on else MUTED,
            highlightbackground=LIME if on else LINE)

    def toggle_live(self, force: bool = False):
        from saydo.voice import Listener

        if self.listener and not force:
            self.listener.stop()
            self.listener = None
            self.session = None
            self.settings.live = False
            self.settings.save()
            self.log("Live mode off")
        elif not self.listener:
            listener = Listener(self._live_heard, device=self.settings.mic or None,
                                muted=lambda: self.speaker.busy or self.talking)
            try:
                listener.start()
            except Exception as exc:  # noqa: BLE001
                self.log(f"mic: {exc}")
                return
            self.listener = listener
            self.settings.live = True
            self.settings.save()
            self.session = None
            self.log('Live session on. Say "Saydo, …" to start; after Saydo answers, just keep '
                     "talking. Say “bye” to end the conversation.")
            self.speaker.say("Hi, I'm listening.", force=True)
        self._paint_live()

    def _live_heard(self, wav: bytes):
        """Runs on the listener's thread for each thing said."""
        from saydo.brains import Decider, make_brain
        from saydo.cli import addressed_to_saydo
        from saydo.voice import is_silent, looks_like_noise, transcribe

        if self.busy or self.talking or self.speaker.busy or is_silent(wav):
            return
        self.set_status("hearing", LIME)
        try:
            text = transcribe(wav, self.settings.stt, self.settings.language or None)
        except Exception as exc:  # noqa: BLE001
            self.log(f"voice: {exc}")
            self.set_status("ready")
            return
        if looks_like_noise(text):
            self.set_status("ready")
            return
        from saydo.session import Session

        try:
            brain = make_brain(self.settings.model)
            if self.session is None or self.session.brain.name != brain.name:
                self.session = Session(brain)
            checker = Decider(make_brain(self.settings.fast_model) if self.settings.fast_model
                              else brain)
        except Exception as exc:  # noqa: BLE001
            self.log(f"error: {exc}")
            self.set_status("ready")
            return
        if brain.name == "demo":
            self.log("Live session needs a real model: pick one in Settings.")
            self.set_status("ready")
            return
        # In the middle of a conversation every sentence counts; otherwise only what is
        # meant for Saydo.
        if not self.session.listening_closely and not addressed_to_saydo(text, checker):
            self.log(f'(not for me) "{text}"')
            self.set_status("ready")
            return
        self.log(f'you: "{text}"')
        from saydo import quick

        if quick.match(text):  # instant commands need no conversation round
            self.session.history.append(("user", text))
            self.call_ui(lambda: self.start_run(text, from_session=True), wait=False)
            return
        self.set_status("thinking", LIME)
        try:
            reply = self.session.respond(text, self._look())
        except Exception as exc:  # noqa: BLE001
            self.log(f"error: {exc}")
            self.set_status("ready")
            return
        if reply.say:
            self.log(f"saydo: {reply.say}")
            self.speaker.say(reply.say, force=True)
        if reply.end:
            self.session.last_reply_at = 0.0
            self.log('(conversation ended: say "Saydo, …" to start again)')
        if reply.do:
            task = reply.do
            self.call_ui(lambda: self.start_run(task, from_session=True), wait=False)
        else:
            self.set_status("listening", LIME)

    # ---- updates ---------------------------------------------------------------
    def _check_update(self):
        from saydo.update import latest

        found = latest()
        if found:
            version, url = found
            self.update_url = url

            def show():
                self.update_label.configure(text=f"  New version {version} is out · click to get it  ")
                self.update_label.pack(fill="x", padx=12, pady=(0, 10))
            self.call_ui(show, wait=False)

    def open_update(self):
        import webbrowser

        if self.update_url:
            webbrowser.open(self.update_url)

    # ---- running -----------------------------------------------------------
    def submit(self):
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            self.log(f'you: "{text}"')
            self.start_run(text)

    def start_run(self, request: str, from_session: bool = False):
        if self.busy:
            self.log("busy: press Stop first")
            return
        self.busy = True
        self.stop.reset()
        self.set_status(MODE_LABELS[self.settings.mode].lower() + "…", LIME)
        threading.Thread(target=self._run, args=(request, from_session), daemon=True).start()

    def _look(self):
        from saydo.screen import capture

        if not WINDOWS:  # Windows keeps the companion out of captures by itself
            self.ui_companion.hide()
        # Free plans count image tokens per minute: a smaller picture goes further.
        side = 1024 if self.settings.model.startswith("groq:") else 1280
        return capture(monitor=self.settings.monitor, max_side=side)

    def _confirm(self, action, reason) -> bool:
        return bool(self.call_ui(lambda: messagebox.askyesno(
            "Saydo asks first", f"{action}\n\n{reason}.\n\nRun it?", parent=self.root),
            timeout=600))

    def _run(self, request: str, from_session: bool = False):
        from pathlib import Path

        from saydo.agent import Agent, Journal
        from saydo.brains import Decider, make_brain
        from saydo.notes import current_notes
        from saydo.config import HOME
        from saydo.hands import DryHands, GuideHands, LiveHands

        mode = self.settings.mode
        if self.listener:
            self.listener.paused = True  # do not hear Saydo's own actions or voice
        self.call_ui(self.draw_layer.clear, wait=False)
        try:
            brain = make_brain(self.settings.model)
            fast = make_brain(self.settings.fast_model) if self.settings.fast_model else brain
            if mode == "drive":
                hands = LiveHands(self.stop, self.ui_companion, out=self.log,
                                  watch_user=self.settings.takeover,
                                  return_mouse=self.settings.give_back)
            elif mode == "guide":
                hands = GuideHands(self.log, self.ui_companion)
            else:
                hands = DryHands(self.log, self.ui_companion)
            agent = Agent(brain, hands, self._look, self._confirm, out=self.log,
                          max_rounds=self.settings.rounds, journal=Journal(Path(HOME) / "runs"),
                          say=(lambda text: self.speaker.say(text, force=True)) if from_session
                          else self.speaker.say, grid=self.settings.grid,
                          decider=Decider(fast) if fast.name != "demo" else None,
                          notes=current_notes)
            agent.last_quick = self.last_quick
            result = agent.run(request)
            self.last_quick = agent.last_quick
            word = "done" if result.finished else ("stopped" if result.stopped else "not finished")
            self.log(f"{word}: {result.steps} action(s)")
            if from_session and self.session:
                self.session.task_finished(request, result.finished, result.notes)
                if mode == "dry":
                    self.speaker.say("That was a dry run, so I only showed the plan. "
                                     "Switch to Drive to let me do it.", force=True)
                elif not result.finished and not result.stopped:
                    self.speaker.say("I could not finish that.", force=True)
                elif result.finished and not result.notes:
                    self.speaker.say("Done.", force=True)
        except Exception as exc:  # noqa: BLE001 - show every failure in plain words
            self.log(f"error: {exc}")
            try:
                Journal(Path(HOME) / "runs").write(kind="error", request=request, error=str(exc))
            except OSError:
                pass
        finally:
            if self.listener:
                threading.Timer(1.0, lambda: setattr(self.listener, "paused", False)
                                if self.listener else None).start()
            self.busy = False
            self.set_status("ready")
            self.root.after(1500, lambda: self.call_ui(self.companion.hide, wait=False))

    def stop_now(self):
        self.stop.tripped = True
        self.speaker.stop()
        self.set_status("stopping", "#ff6b4a")

    # ---- global keys ---------------------------------------------------------
    def _start_keys(self):
        try:
            from pynput import keyboard
        except ImportError:
            self.log('Push to talk and Esc-twice need: pip install "saydo[app]"')
            return
        mods, main = parse_hotkey(self.settings.talk_hotkey)

        def name(key) -> str:
            if isinstance(key, keyboard.KeyCode):
                return (key.char or "").lower()
            n = key.name or ""
            for m in ("ctrl", "alt", "shift", "cmd"):
                if n.startswith(m):
                    return m
            return n

        def on_press(key):
            n = name(key)
            if n == "esc":
                self.stop.press_escape()
                self.call_ui(self.speaker.stop, wait=False)
                if self.stop.tripped:
                    self.set_status("stopped", "#ff6b4a")
                return
            self.held.add(n)
            if n == main and mods <= self.held:
                self.call_ui(self.talk_down, wait=False)

        def on_release(key):
            n = name(key)
            self.held.discard(n)
            if self.talking and (n == main or n in mods):
                self.call_ui(self.talk_up, wait=False)

        self.listener = keyboard.Listener(on_press=on_press, on_release=on_release, daemon=True)
        self.listener.start()

    # ---- settings ------------------------------------------------------------
    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("Saydo settings")
        win.configure(bg=BG, padx=16, pady=14)
        win.attributes("-topmost", True)
        font = ("Segoe UI", 10) if WINDOWS else ("Helvetica", 12)

        def label(text, r):
            tk.Label(win, text=text, bg=BG, fg=MUTED, font=font, anchor="w").grid(row=r, column=0, sticky="w", pady=3)

        label("Model", 0)
        model = ttk.Combobox(win, values=MODEL_CHOICES, width=42)
        model.set(self.settings.model)
        model.grid(row=0, column=1, pady=3)
        label("Voice to text", 1)
        stt = ttk.Combobox(win, values=["groq", "openai", "local", "offline"], width=42, state="readonly")
        stt.set(self.settings.stt)
        stt.grid(row=1, column=1, pady=3)
        label("Language (en, ur, hi…)", 2)
        lang = tk.Entry(win, width=45)
        lang.insert(0, self.settings.language)
        lang.grid(row=2, column=1, pady=3)
        from saydo.voice import friendly_name, input_devices

        mics = {friendly_name(n): n for n in input_devices()}
        label("Microphone", 13 + len(KEY_NAMES))
        mic = ttk.Combobox(win, values=["(system default)"] + list(mics), width=42, state="readonly")
        mic.set(friendly_name(self.settings.mic) if self.settings.mic else "(system default)")
        mic.grid(row=13 + len(KEY_NAMES), column=1, pady=3)
        label("Talk shortcut", 3)
        hotkey = tk.Entry(win, width=45)
        hotkey.insert(0, self.settings.talk_hotkey)
        hotkey.grid(row=3, column=1, pady=3)
        speak = tk.BooleanVar(value=self.settings.speak_replies)
        tk.Checkbutton(win, text="Speak replies (on this computer)", variable=speak, bg=BG, fg=INK,
                       selectcolor=PANEL, activebackground=BG, font=font).grid(row=4, column=1, sticky="w")
        comp = tk.BooleanVar(value=self.settings.companion)
        tk.Checkbutton(win, text="Show the on-screen companion", variable=comp, bg=BG, fg=INK,
                       selectcolor=PANEL, activebackground=BG, font=font).grid(row=5, column=1, sticky="w")
        tk.Label(win, text="API keys (saved in your system keychain, never in a file)", bg=BG,
                 fg=LIME, font=font).grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 4))
        entries = {}
        for i, key in enumerate(KEY_NAMES):
            label(key, 7 + i)
            e = tk.Entry(win, width=45, show="•")
            e.grid(row=7 + i, column=1, pady=2)
            entries[key] = e

        r = 14 + len(KEY_NAMES)
        label("Fast model (yes/no checks)", r)
        fast = ttk.Combobox(win, values=["(same as Model)", "groq:openai/gpt-oss-20b",
                                         "groq:qwen/qwen3.8-27b", "gemini:gemini-2.5-flash-lite",
                                         "openai:gpt-4.1-nano"], width=42)
        fast.set(self.settings.fast_model or "(same as Model)")
        fast.grid(row=r, column=1, pady=3)
        checks = {}
        for i, (name, text) in enumerate([
                ("grid", "Grid on screenshots (more exact clicks)"),
                ("takeover", "Stop when I move the mouse myself"),
                ("give_back", "Put my mouse back when a task ends"),
                ("check_updates", "Check for new versions")]):
            checks[name] = tk.BooleanVar(value=getattr(self.settings, name))
            tk.Checkbutton(win, text=text, variable=checks[name], bg=BG, fg=INK, selectcolor=PANEL,
                           activebackground=BG, font=font).grid(row=r + 1 + i, column=1, sticky="w")

        def edit_notes():
            import os
            import subprocess

            from saydo.notes import ensure_file

            path = ensure_file()
            if WINDOWS:
                os.startfile(path)  # noqa: S606 - the user's own notes file
            else:
                subprocess.Popen(["open" if MAC else "xdg-open", path])

        tk.Button(win, text="Edit per-app notes…", command=edit_notes, bg=BG, fg=INK,
                  relief="flat", font=font, highlightthickness=1).grid(
                      row=r + 5, column=0, sticky="w", pady=(10, 0))

        def save():
            self.settings.model = model.get().strip() or "demo"
            f = fast.get().strip()
            self.settings.fast_model = "" if f.startswith("(") else f
            for name, var in checks.items():
                setattr(self.settings, name, var.get())
            self.settings.stt = stt.get()
            self.settings.language = lang.get().strip()
            self.settings.talk_hotkey = hotkey.get().strip() or "ctrl+space"
            self.settings.speak_replies = speak.get()
            self.settings.companion = comp.get()
            self.settings.mic = mics.get(mic.get(), "")
            self.recorder.device = self.settings.mic or None
            self.settings.save()
            self.speaker.enabled = self.settings.speak_replies
            stored = True
            for key, e in entries.items():
                if e.get().strip():
                    stored = save_key(key, e.get().strip()) and stored
            if not stored:
                self.log("No system keychain found: keys are kept for this session only.")
            self.model_label.configure(text=self.settings.model)
            self.talk.configure(text=self._talk_text())
            self.log("settings saved (restart to apply a new talk shortcut)")
            win.destroy()

        tk.Button(win, text="Save", command=save, bg=LIME, fg=BG, relief="flat", padx=16,
                  font=font).grid(row=r + 5, column=1, sticky="e", pady=(12, 0))

    def serve_wakeups(self, lock) -> None:
        """Opening Saydo again brings this panel to the front instead of a second copy."""
        def loop():
            while True:
                try:
                    conn, _ = lock.accept()
                except OSError:
                    return
                conn.close()

                def front():
                    self.root.deiconify()
                    self.root.lift()
                    self.root.attributes("-topmost", True)
                    self.root.focus_force()
                    self.log("(Saydo is already open: here it is)")
                self.call_ui(front, wait=False)

        threading.Thread(target=loop, daemon=True).start()

    def quit(self):
        self.stop.tripped = True
        if self.listener:
            self.listener.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def wake_running_copy() -> bool:
    """Ask the Saydo that is already open to come to the front."""
    import socket

    try:
        with socket.create_connection(("127.0.0.1", 47831), timeout=2) as s:
            s.sendall(b"show")
        return True
    except OSError:
        return False


def main() -> int:
    lock = claim_single_instance()
    if lock is None:
        if not wake_running_copy():
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            messagebox.showinfo("Saydo", "Saydo is already open.", parent=root)
            root.destroy()
        return 0
    app = SaydoApp()
    app.serve_wakeups(lock)
    app.run()
    lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
