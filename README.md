<h1 align="center">Saydo: open-source OpenAI Skydive alternative</h1>

<p align="center"><b>Say it. Done.</b> A free, open-source AI computer-use agent. Tell it what you want in words or by voice, and it looks at your screen, then clicks, types and scrolls for you.</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-c6f432?labelColor=111" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-111?logo=python&logoColor=c6f432" alt="Windows, macOS, Linux">
  <img src="https://img.shields.io/badge/python-3.10%2B-111" alt="Python 3.10+">
  <a href="https://shahan27348.github.io/saydo/"><img src="https://img.shields.io/badge/website-saydo-c6f432?labelColor=111" alt="Website"></a>
</p>

<p align="center">
  <img src="assets/saydo-terminal.png" alt="Saydo running in a terminal: a spoken request becomes clicks and typing, shown first as a dry run." width="760">
</p>

**Saydo** is an open-source **Skydive alternative**: an AI agent that operates your computer the way you would. You describe a task ("open YouTube and search lofi", "rename these files", "fill this form with my address"). Saydo takes a screenshot, asks the model you chose what to do next, and runs each action the moment the model writes it. It works with **any model**: OpenAI, Anthropic Claude, Google Gemini, OpenRouter, Groq, or a free local model through Ollama or LM Studio. It runs on **Windows, macOS and Linux**, and it is MIT licensed.

If you are looking for an **OpenAI Skydive alternative that is open source**, free, works with your own API key or a local model, and does not lock you into one vendor, Saydo is built for that.

## Features

- **Any model, one string.** `openai:gpt-4.1-mini`, `anthropic:claude-sonnet-4-5`, `gemini:gemini-2.5-flash`, `openrouter:...`, `groq:...`, `ollama:qwen2.5vl`, `lmstudio:...`, or any OpenAI-compatible server. No vendor SDKs: each one is a small HTTP call.
- **Free and local if you want.** Run a vision model with Ollama or LM Studio. Nothing leaves your computer.
- **Acts while the model is still writing.** The answer streams in, and each line (`click 420 310`, `type "hello"`, `key ctrl+l`) runs as soon as it is complete.
- **Quick commands with no model.** "scroll down", "new tab", "press ctrl+s", "type hello", "open notepad" run instantly with no key and no network.
- **Voice.** `saydo listen` records your voice and turns it into a task. Use Groq or OpenAI Whisper, or a Whisper server on your own machine. Urdu, Hindi, Arabic and many other languages are supported.
- **Dry run by default.** Saydo shows exactly what it would click and type, mapped to real screen pixels, and touches nothing until you add `--live`.
- **A guard on every action.** It always asks before anything that sends, pays, deletes or confirms. It refuses to type things that look like API keys, card numbers or destructive shell commands, and it never presses combos like Alt+F4 or Ctrl+Alt+Del.
- **Two emergency brakes.** Press Esc twice, or push the mouse into a screen corner, and everything stops.
- **Multi-monitor and HiDPI aware.** Screenshots are downscaled for the model, and coordinates are mapped back to the real display.
- **A readable log.** Every run writes a JSON line per action to `~/.saydo/runs/`. Screenshots are never saved.

## Install

You need Python 3.10 or newer.

```bash
git clone https://github.com/shahan27348/saydo
cd saydo
pip install -e ".[live]"          # add ,voice for the microphone: ".[live,voice]"
saydo check                       # what works on this computer
saydo demo                        # offline dry run, no key needed
```

On macOS, allow your terminal under **System Settings > Privacy & Security** in **Screen Recording** and **Accessibility**.

## Usage

```bash
# 1. Dry run with a real model: see the plan, nothing is clicked
export OPENAI_API_KEY=sk-...        # PowerShell: $env:OPENAI_API_KEY="sk-..."
saydo do "open youtube and search for lofi beats" --model openai:gpt-4.1-mini

# 2. Looks right? Let it act
saydo do "open youtube and search for lofi beats" --model openai:gpt-4.1-mini --live

# Free, local, private (install Ollama, then: ollama pull qwen2.5vl)
saydo do "open settings and turn on dark mode" --model ollama:qwen2.5vl --live

# Talk instead of typing
saydo listen --model gemini:gemini-2.5-flash --stt groq --language ur --live

# Instant, no model at all
saydo do "scroll down a lot" --live
```

Set `SAYDO_MODEL` to skip `--model` each time. Run `saydo models` to see every model string.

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
    B[Esc twice or<br/>mouse to a corner] -.->|stop| H
```

The action language is small on purpose, so any model can write it:

| Action | Example |
| --- | --- |
| click / double / right / move | `click 420 310` |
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
| Platforms | Windows, macOS, Linux |
| Dry run before acting | Yes, the default |

## Safety

Saydo controls a real mouse and keyboard. Start with dry runs. Live mode asks you to type `yes` first and counts down from 3. Each action passes the guard in [`src/saydo/guard.py`](src/saydo/guard.py), which you can read in a minute. API keys are read from environment variables when needed and never written to disk.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The code is short and split by job: `screen.py` (look), `brains.py` (think), `actions.py` (the language), `guard.py` (safety), `hands.py` (act), `agent.py` (the loop), `voice.py` and `cli.py`. Pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Website

<p align="center"><img src="assets/saydo-website.png" alt="The Saydo website: Say it. Done." width="760"></p>

## Keywords

OpenAI Skydive alternative, open-source Skydive alternative, free computer-use agent, AI agent that controls your computer, voice-controlled desktop automation, local LLM computer use, Ollama computer use, Windows AI agent.

## License

[MIT](LICENSE) © 2026 Shahan
