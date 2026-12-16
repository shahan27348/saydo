<h1 align="center">Saydo: open-source OpenAI Skydive alternative</h1>

<p align="center"><b>Say it. Done.</b> A free, open-source AI computer-use agent. Tell it what you want in words or by voice, and it looks at your screen, then clicks, types and scrolls for you.</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-c6f432?labelColor=111" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-111?logo=python&logoColor=c6f432" alt="Windows, macOS, Linux">
  <img src="https://img.shields.io/badge/python-3.10%2B-111" alt="Python 3.10+">
  <a href="https://saydo-agent.vercel.app/"><img src="https://img.shields.io/badge/website-saydo-c6f432?labelColor=111" alt="Website"></a>
</p>

<p align="center">
  <img src="assets/saydo-terminal.png" alt="Saydo running in a terminal: a spoken request becomes clicks and typing, shown first as a dry run." width="760">
</p>

**Saydo** is an open-source **Skydive alternative**: an AI agent that operates your computer the way you would. You describe a task ("open YouTube and search lofi", "rename these files", "fill this form with my address"). Saydo takes a screenshot, asks the model you chose what to do next, and runs each action the moment the model writes it. It works with **any model**: OpenAI, Anthropic Claude, Google Gemini, OpenRouter, Groq, or a free local model through Ollama or LM Studio. It runs on **Windows, macOS and Linux**, and it is MIT licensed.

If you are looking for an **OpenAI Skydive alternative that is open source**, free, works with your own API key or a local model, and does not lock you into one vendor, Saydo is built for that.

<p align="center"><img src="assets/saydo-app.png" alt="The Saydo desktop app: a small panel with Dry run, Drive and Guide modes and push to talk, and the on-screen companion ring that shows where Saydo will click." width="760"></p>

## Features

- **Desktop app with push to talk.** A small always-on-top panel. Hold **Ctrl+Space**, say what you want, let go. Type into it if you prefer. One code base for Windows, macOS and Linux.
- **Live session: talk with Saydo.** Click *Start a live session* and have a conversation. Saydo answers out loud, remembers what was said ("now pause it" works), answers questions about what is on your screen, and does the work when you ask for it. After it replies, keep talking without saying its name; say "bye" to end. It never hears its own voice.
- **Live mode on the command line.** `saydo live` keeps listening and acts on what you say. Saydo listens all the time, cuts your speech into requests by itself, and acts on the ones meant for it: anything that starts with "Saydo, …", or that a small yes/no model judges to be a request for the computer. It stops listening while it acts or speaks, so it never hears itself.
- **Exact clicks with a grid.** The screenshot the model sees carries a faint numbered grid every 100 pixels, so the model reads coordinates instead of guessing them.
- **A fast second model for quick decisions.** Set a *fast model* (for example `groq:openai/gpt-oss-20b`) and Saydo uses it for yes/no questions: "was that meant for me?" and "is the task really finished on this screen?". The big model only plans.
- **Checks before it says done.** In Drive mode, when the model says it is finished right after acting, Saydo takes a fresh screenshot and checks first.
- **Steps back when you touch the mouse.** Move the mouse yourself while Saydo drives and it stops at once, so you can take over. Optionally it puts your pointer back where it was when a task ends.
- **Guide mode draws on your screen.** Arrows and rings with labels appear over any app (see-through and click-through), then fade after a few seconds.
- **Per-app notes.** Write how you like each app to be used in `~/.saydo/notes.md` (`[gmail] Save as drafts, never send`). The notes for the window in front go to the model.
- **Websites and searches instantly.** "Open YouTube", "open youtube and search lofi music", "search cricket score on google" open the right page in your default browser with no model at all.
- **Waits out rate limits.** On a free plan the model may say "too many requests": Saydo waits the few seconds it is told to and carries on.
- **Update notice and a speed check.** The app tells you when a new version is out, and `saydo bench` times screen capture and your model.
- **On-screen companion.** A lime ring flies to the exact spot Saydo is about to click, with a short label, so you always see where it is going. On Windows it stays out of Saydo's own screenshots.
- **Three modes.** **Dry run** shows what it would do and touches nothing. **Drive** moves the mouse and types. **Guide** never acts: it points at each spot and explains, so you learn the steps yourself.
- **Any model, one string.** `openai:gpt-4.1-mini`, `anthropic:claude-sonnet-4-5`, `gemini:gemini-2.5-flash`, `openrouter:...`, `groq:...`, `ollama:qwen2.5vl`, `lmstudio:...`, or any OpenAI-compatible server. No vendor SDKs: each one is a small HTTP call.
- **Free and local if you want.** Run a vision model with Ollama or LM Studio, and turn speech into text on your own machine (`--stt offline`). Nothing leaves your computer.
- **Acts while the model is still writing.** The answer streams in, and each line (`click 420 310`, `type "hello"`, `key ctrl+l`) runs as soon as it is complete.
- **Instant commands with no model.** "scroll down", "new tab", "press ctrl+s", "type hello" and "open notepad" run immediately, with no key and no network. After a scroll, "again" or "a little more" also work.
- **Voice in, in your language.** Use Groq or OpenAI Whisper, a Whisper server on this computer, or fully offline faster-whisper. Urdu, Hindi, Arabic, French and dozens more.
- **Spoken replies (optional).** Saydo can read its answers aloud with your system voice, with no key and no network. Esc cuts it off.
- **MCP server.** `saydo mcp` lets Claude Code, Cursor, Codex and other agents look at the screen and run tasks through the same guard.
- **A guard on every action.** It always asks before anything that sends, pays, deletes or confirms. It refuses to type things that look like API keys, card numbers or destructive shell commands, and it never presses combos like Alt+F4 or Ctrl+Alt+Del.
- **Two emergency brakes.** Press Esc twice, or push the mouse into a screen corner, and everything stops.
- **Multi-monitor and HiDPI aware.** Screenshots are downscaled for the model, and coordinates are mapped back to real pixels.
- **Replay with timings.** Every run writes one JSON line per action to `~/.saydo/runs/`, and `saydo replay` prints it as a timeline. Screenshots are never saved.
- **Keys stay safe.** The app stores API keys in your system keychain (Windows Credential Manager, macOS Keychain), never in a file.

## Install

**Download (no Python needed).** Get the latest build from the [Releases page](https://github.com/shahan27348/saydo/releases/latest):

- Windows: `Saydo-Setup-…-windows-x64.exe` (installer) or the portable zip
- macOS (Apple silicon): `Saydo-macos-arm64.zip`, then drag Saydo to Applications. The app is not signed yet, so the first time, right-click it and choose **Open**.
- Linux: `Saydo-linux-x86_64.tar.gz`

**From source** (Python 3.10 or newer):

```bash
git clone https://github.com/shahan27348/saydo
cd saydo
pip install -e ".[all]"           # app, voice, speech and MCP; or just ".[live]" for the CLI
saydo check                       # what works on this computer
saydo demo                        # offline dry run, no key needed
saydo app                         # open the desktop app
```

On macOS, allow Saydo (or your terminal) under **System Settings > Privacy & Security** in **Screen Recording**, **Accessibility** and **Input Monitoring**.

## Usage

**The app.** Open Saydo, click **Settings**, pick a model and paste its key, choose a mode, then hold **Ctrl+Space** and talk.

**The command line:**

```bash
# 1. Dry run with a real model: see the plan, nothing is clicked
export OPENAI_API_KEY=sk-...        # PowerShell: $env:OPENAI_API_KEY="sk-..."
saydo do "open youtube and search for lofi beats" --model openai:gpt-4.1-mini

# 2. Looks right? Let it act
saydo do "open youtube and search for lofi beats" --model openai:gpt-4.1-mini --live

# Guide mode: it points, you click
saydo do "how do I turn on dark mode" --model gemini:gemini-2.5-flash --guide

# Free, local, private (install Ollama, then: ollama pull qwen2.5vl)
saydo do "open settings and turn on dark mode" --model ollama:qwen2.5vl --live

# Talk instead of typing, and hear the replies
saydo listen --model gemini:gemini-2.5-flash --stt groq --language ur --live --speak

# Instant, no model at all
saydo do "scroll down a lot" --live
saydo do "again" --live

# Hands-free: keep listening, say "Saydo, open notepad"
saydo live --model groq:qwen/qwen3.8-27b --fast-model groq:openai/gpt-oss-20b --live

# How fast is capture and your model?
saydo bench --model groq:qwen/qwen3.8-27b

# Your per-app notes
saydo notes

# What happened, with timings
saydo replay
```

Set `SAYDO_MODEL` to skip `--model` each time. Run `saydo models` to see every model string.

## Use it from other agents (MCP)

Add Saydo to Claude Code, Cursor or any MCP client:

```json
{ "mcpServers": { "saydo": { "command": "saydo", "args": ["mcp"], "env": { "SAYDO_MODEL": "openai:gpt-4.1-mini" } } } }
```

Tools: `look` (a screenshot), `do_task(request, mode)` and `act(line)`. Every action passes the guard. Drive mode over MCP stays off unless you set `SAYDO_MCP_ALLOW_DRIVE=1`.

## How it works

```mermaid
flowchart LR
    Y[You: words or voice] --> Q{Quick command?}
    Q -- yes --> G
    Q -- no --> S[Screenshot<br/>downscaled]
    S --> M[Your model<br/>writes one action per line]
    M -->|each line as it arrives| G[Guard<br/>allow, ask or block]
    G --> H[Hands<br/>mouse and keyboard]
    H -->|next round| S
    H -.->|shows where| C[On-screen companion]
    B[Esc twice or<br/>mouse to a corner] -.->|stop| H
```

The action language is small on purpose, so any model can write it:

| Action | Example |
| --- | --- |
| click / double / right / move | `click 420 310` |
| point (Guide mode) | `point 420 310 "Click Save"` |
| arrow (draws an arrow) | `arrow 200 120 420 310 "This one"` |
| circle (draws a ring) | `circle 420 310 40 "Here"` |
| drag | `drag 100 200 400 200` |
| type | `type "hello world"` |
| key | `key ctrl+shift+t` |
| scroll | `scroll down 5` |
| wait | `wait 0.5` |
| note | `note "Opening your inbox"` |
| done | `done` |

## Why pick Saydo as your Skydive alternative

| | Saydo |
| --- | --- |
| Price | Free, MIT licensed |
| Source code | Open: read every line that touches your mouse |
| Models | Any: OpenAI, Claude, Gemini, OpenRouter, Groq, Ollama, LM Studio |
| Runs fully offline | Yes, with a local model |
| Platforms | Windows, macOS, Linux: one app, one code base |
| Desktop app | Push to talk or hands-free Live mode, on-screen companion, Dry run / Drive / Guide |
| Click accuracy | Numbered grid on every screenshot, plus a check before "done" |
| You stay in control | Move the mouse and it stops; Esc twice; screen-corner brake |
| Works with other agents | Built-in MCP server |
| Dry run before acting | Yes, the default |

## Safety

Saydo controls a real mouse and keyboard. Start with dry runs. Live mode asks you to type `yes` first and counts down from 3. Each action passes the guard in [`src/saydo/guard.py`](src/saydo/guard.py), which you can read in a minute. API keys are read from environment variables when needed and never written to disk.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The code is split by job: `screen.py` (look), `brains.py` (think), `actions.py` (the language), `guard.py` (safety), `hands.py` (act), `agent.py` (the loop), `app.py` (desktop app and companion), `voice.py` and `speak.py`, `mcp_server.py`, `config.py` and `cli.py`. Build installers with `python packaging/build.py`. Pushing a `v*` tag builds Windows, macOS and Linux releases in GitHub Actions. Pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Website

<p align="center"><img src="assets/saydo-website.png" alt="The Saydo website: Say it. Done." width="760"></p>

## Keywords

OpenAI Skydive alternative, open-source Skydive alternative, free computer-use agent, AI agent that controls your computer, voice-controlled desktop automation, local LLM computer use, Ollama computer use, Windows AI agent.

## License

[MIT](LICENSE) © 2026 Shahan
