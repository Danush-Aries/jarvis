# Jarvis — Zero-API-Key Autonomous AI Assistant

> **One core, four interfaces and configurable provider fallback. Run locally with Ollama.**

<p align="center">
  <img src="https://img.shields.io/github/actions/workflow/status/Danush-Aries/jarvis/ci.yml?branch=main&style=flat-square" alt="build">
  <img src="https://img.shields.io/badge/license-MIT-00ff41?style=flat-square" alt="license">
  <img src="https://img.shields.io/badge/made%20with-Python%203.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="python">
  <img src="https://img.shields.io/badge/Claude%20Max-supported-D97757?style=flat-square&logo=anthropic&logoColor=white" alt="claude">
  <img src="https://img.shields.io/badge/Ollama-fallback-000000?style=flat-square&logo=ollama&logoColor=white" alt="ollama">
</p>

## Why this exists

Jarvis runs a CLI, web dashboard, voice interface and scheduler over one task router.
The router walks each configured tier in order, skipping unavailable providers and
falling back after provider errors. The checked-in chat tier prefers the Anthropic
API, then Claude CLI, then local Ollama. The CLI requires an existing login.
OpenAI, Groq, Gemini and DeepSeek require both credentials and model entries
in the selected tier. Provider support does not guarantee that a particular model
ID is still served. Check your account before enabling a paid route.

## Quickstart

```bash
git clone https://github.com/Danush-Aries/jarvis && cd jarvis
./bootstrap.sh                # or: ./bootstrap.sh all  (voice + web + daemon)
source .venv/bin/activate
jarvis doctor                 # what's live on this box
jarvis chat                   # terminal chat
jarvis ask "Give me a short Python study plan"
jarvis voice                  # optional: needs ./bootstrap.sh all and a microphone
```

For local model inference, install and start Ollama, run `ollama pull llama3.1`,
and configure the relevant tiers in `config.yaml` with just `ollama/llama3.1`.
This does not disable networked skills or external tools.
Keep the dashboard on loopback. It exposes local capabilities and task execution
without user authentication.

### Offline checks

Use Python 3.11 or newer in a fresh virtual environment. These checks use
test doubles for the kernel and provider responses. No model accounts are needed.

```bash
python -m pip install -e '.[web]' pytest
python tests/smoke.py
python -m pytest -q
jarvis --help
jarvis skills --no-mcp
```

## How it works

- **Router (`jarvis/providers/router.py`)** walks task tiers top-to-bottom, skips unavailable backends and appends the local fallback when available. `claude-code/*` shells out to the `claude` CLI with `--strict-mcp-config --setting-sources user` (cuts a ~2 minute cold start to ~4s).
- **Seven agents** (`chat`, `coding`, `hacking`, `automation`, `openclaw`, `trader`, `hermes`) picked by keyword fast-path then a cheap classifier model. Force one with `--agent <name>`.
- **OpenClaw desktop control** — Wayland (`wtype`/`grim`/`wl-copy`), X11 (`xdotool`/`scrot`/`xclip`), macOS built-ins; each skill self-detects and reports missing backends instead of failing silently.
- **Wake-word voice loop** — energy-based VAD (records until you stop, not a timer), `faster-whisper` STT, edge-tts → piper → espeak TTS fallback chain.
- **Autonomy gate** — `approval_required_for` in `config.yaml` hard-stops destructive shell (`shell.destructive`) and the `http.post` and `net.send` skill names even in autonomous mode.

## Interfaces

```bash
jarvis chat              # interactive terminal (default)
jarvis ask "fix the bug in app.py and run the tests"
jarvis ask --agent hacking "recon example.com"
jarvis ask --agent hermes "open my email in the browser and summarise the top 3"
jarvis web               # local dashboard at http://127.0.0.1:8787   (needs [web])
jarvis daemon            # scheduled/autonomous background jobs        (needs [daemon])
jarvis voice             # "hey jarvis" voice loop                     (needs [voice] + mic)
jarvis skills            # list every registered skill (incl. MCP tools)
jarvis doctor            # capability report
```

## Agents

| Agent | What it does |
|-------|--------------|
| `chat` | Concise general assistant. |
| `coding` | Engineering mode — read, edit, run, verify code. |
| `hacking` | Authorised offensive-security mode (PTES), wired to MCP security tools. |
| `automation` | Errands across connected tools (mail, calendar, notes, shell). |
| `openclaw` | Desktop operator — drives apps, browser, keyboard, screen, clipboard. |
| `trader` | Market data, quotes and analysis. |
| `hermes` | Autonomous operator — chains desktop, browser, shell, code, and the `claude.code` delegate end-to-end. |

## Providers & the Claude Max story

- **`claude-code/*`** (e.g. `claude-code/sonnet`, `claude-code/haiku`) — routes through the `claude` CLI using your **Claude Max/Pro subscription** (OAuth, no API key). Runs as `claude -p --output-format json --strict-mcp-config --setting-sources user` — the last two flags cut cold start from minutes to ~4s.
- **`claude-*`** (no prefix, e.g. `claude-sonnet-4-6`) — paid **Anthropic API** via LiteLLM, used only if `ANTHROPIC_API_KEY` is set.
- **Everything else** (`openai/*`, `groq/*`, `gemini/*`, `deepseek/*`, …) — via LiteLLM when the matching key is present.
- **`ollama/*`** — local fallback when the server and requested model are available.

The subscription completion path has no native function-calling. To actually *act* on the Max plan, the `claude.code` skill delegates a full agentic Claude Code run — its own tools, MCP servers, and skills — that can read/write files and run commands.

## Desktop control (OpenClaw)

| Skill | Purpose |
|-------|---------|
| `openclaw.launch_app` | Open a desktop app by command/name |
| `openclaw.open` | Open a file, folder, or URL with the default handler |
| `openclaw.browse` | Open a URL in a (named or default) browser |
| `openclaw.type` | Type text into the focused window |
| `openclaw.key` | Press a key/hotkey (e.g. `ctrl+t`, `Return`) |
| `openclaw.screenshot` | Capture the screen to a PNG |
| `openclaw.click` | Move the mouse and click |
| `openclaw.clipboard_set` / `openclaw.clipboard_get` | Read/write the clipboard |

Backends detected per session — **Wayland**: `wtype` / `grim` / `wl-copy`; **X11**: `xdotool` / `scrot` / `xclip`; **macOS**: built-ins. Each skill reports clearly if a backend is missing instead of failing silently. For fine in-browser control (navigate, click, fill, snapshot) use the Playwright MCP server, surfaced via the MCP bridge as `mcp.playwright.*`.

## Architecture

```
jarvis/
interfaces/{cli,web,daemon,voice_app}   thin frontends — no business logic
        │  build RequestContext
        ▼
core/kernel.py   ── route ──►  agents/registry.py (agent definitions and routing)
        │                              │ ReAct loop + autonomy gate
        │                              ▼
        │                       skills/  builtins + computer(openclaw) + claude.code
        │                                + MCP bridge + project bridge + plugins
        ▼
providers/router.py   tier-based model choice + fallback
        │   claude-code/* → claude CLI (Max/Pro)   claude-*/openai/* → LiteLLM   ollama/* → local
        ▼
memory/  SQLite: conversations, task_journal (audit), longterm (FTS5), scheduled_jobs
core/capabilities.py  probes OS/keys/audio/tools/desktop → everything self-disables gracefully
```

## Configuration

- `config.yaml` — models, task tiers, autonomy mode, voice, web (non-secret).
- `.env` — API keys only. Any subset; none required.
- `~/.jarvis/` — SQLite DB + drop-in `plugins/*.py` (auto-loaded `@skill`s).

## Docker

```bash
docker compose up -d --build         # jarvis (web) + ollama
docker compose exec ollama ollama pull llama3.1
```

## Extend it

Drop a file in `~/.jarvis/plugins/`:
```python
from jarvis.skills import skill

@skill(name="weather.now", description="Get current weather for a city.",
       parameters={"type":"object","properties":{"city":{"type":"string"}},"required":["city"]})
async def weather_now(city: str) -> str:
    ...
```
Available to agents on next start.

## Stack

Python 3.11+ · `anthropic` / LiteLLM · `faster-whisper` · `edge-tts` / `piper-tts` · `pyautogui` / `xdotool` / `wtype` · FastAPI (web) · APScheduler (daemon) · SQLite + FTS5 (memory) · MCP (Model Context Protocol) bridge · Playwright MCP · Docker + Compose.

## Autonomy & safety

Default mode is `autonomous` (chains tasks without asking). The checked-in gate blocks recognized destructive shell commands, the `http.post` and `net.send` skill names, and recognized order operations. These checks are not a sandbox: plugins, shell commands and delegated tools can perform actions outside these checks. Use only against systems you're authorised to operate or test.

## Contributing

PRs welcome — the plugin surface is a single `@skill` decorator dropped in `~/.jarvis/plugins/`. For new providers, update `jarvis/providers/keychain.py`, `jarvis/core/capabilities.py` and `jarvis/providers/router.py` as needed, then add the model to a tier in `config.yaml`.

## License

MIT — see [LICENSE](./LICENSE).

---

### More from Danush

- [ponytail-for-python](https://github.com/Danush-Aries/ponytail-for-python) — code intelligence for Python codebases
- [Agentic_Systems](https://github.com/Danush-Aries/Agentic_Systems) — reference implementations of agent patterns
- [autonomous-coding-agent](https://github.com/Danush-Aries/autonomous-coding-agent) — full-auto engineering agent
- [computer-use-agent](https://github.com/Danush-Aries/computer-use-agent) — Claude drives your desktop via VNC
- [browser-automation-agent](https://github.com/Danush-Aries/browser-automation-agent) — Claude drives Playwright
- [blinkchat](https://github.com/Danush-Aries/blinkchat) — realtime chat with vibes


---

<p align="center">
  <b>⭐ If this project helps you, star it</b> — stars are how open-source tools get found, and every one directly supports more development.
  <br/><sub>· Found a bug? Open an <a href="https://github.com/Danush-Aries/jarvis/issues">issue</a> · Want to chat? <a href="https://github.com/Danush-Aries/jarvis/discussions">Discussions</a> · Contribute? See <a href="https://github.com/Danush-Aries/jarvis/blob/main/CONTRIBUTING.md">CONTRIBUTING.md</a> ·</sub>
</p>

