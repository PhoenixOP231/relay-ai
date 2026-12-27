<p align="center"><img src="web/src/relay.svg" width="60" alt=""></p>
<h1 align="center">Relay</h1>
<p align="center"><strong>A local-first AI workspace for Windows and the web.</strong><br>
Run Qwen3 offline, connect a hosted model or call a tool directly.</p>
<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/benchmarks.md">Test results</a> ·
  <a href="docs/security.md">Security</a> ·
  <a href="ROADMAP.md">Roadmap</a>
</p>

![Relay calling the Workspace calculator from Qwen3 and displaying the result](docs/media/relay-demo.gif)

**Watch a tool call.** A hall has 18 rows of 24 seats. Qwen3 picks the calculator through the Model Context Protocol (MCP), Relay shows the tool run, and the model returns **432 seats**. The recording skips idle time. [Inspect the answer](docs/media/calculation.png).

## What you control

| Decision | How Relay handles it |
| --- | --- |
| Where a prompt goes | The composer shows the destination. Use local Ollama or save a key for OpenAI, Anthropic, Gemini or OpenRouter. Automatic selection and fallback require confirmation. |
| Which tools can run | Inspect server capabilities, block tools and review the destination and arguments before an external call. Turn off tool discovery for plain chat. |
| What persists | Chat history and explicit memory notes have separate controls. Export answers as Markdown. Provider keys are encrypted with a separate vault key. |
| When work stops | Cancel a run, set usage limits and inspect timings. The connector never automatically replays an interrupted external action. |

| Choose a connection | Inspect a connected server |
| :---: | :---: |
| [![Connect an API key or download a model](docs/media/start.png)](docs/media/start.png) | [![Dark workspace showing the built-in MCP server](docs/media/tools.png)](docs/media/tools.png) |

## Quick start

### Windows desktop

Get the **Windows x64 Standard preview** from the repository’s Releases page. [Windows setup](docs/windows.md) covers checksums, upgrades and removal. Both packages include the desktop app, web interface, Python, SQLite, Ollama and offline WebView2 setup. They run on CPU.

| Package | Download | Best for |
| --- | ---: | --- |
| [Standard](https://github.com/PhoenixOP231/relay-ai/releases/tag/v1.1.0-preview.2) | 379 MB | Connect an API key, download a local model on demand, or start with built-in tools |
| [Offline CPU](https://github.com/PhoenixOP231/relay-ai/releases/tag/v1.1.0-preview.1) | 1.74 GB | Start with Qwen3 1.7B already installed on a disconnected PC |

On first launch, choose **Use an API key** or **Use a local model**. The [model picker](docs/media/download.png) shows the approximate download size before you start. Save the model and select it at the top of the chat. For the [offline workspace](docs/media/workspace.png), Qwen3 is ready on first launch.

Try **“Use the calculator to multiply 18 by 24.”** Open **Settings → How to use Relay** for the built-in guide.

### Run from source

Install Python 3.13, uv and Node.js 24 with npm. From the project root, run

```sh
uv sync --locked
npm ci --prefix web --ignore-scripts
npm --prefix web run build
uv run python manage.py migrate
uv run uvicorn relay.asgi:application --host 127.0.0.1 --port 8765 --lifespan off --no-proxy-headers --no-access-log
```

Open [the local workspace](http://127.0.0.1:8765/), create an account and select **Tools only**. Try this direct call with no model or credentials.

```text
/call Workspace calculate {"expression":"18*24"}
```

For chat, [connect a model](docs/providers.md). To add a server, follow the [MCP examples](docs/mcp.md). Keep the development server on loopback. Local data and generated keys live under `.local/`.

## Inside a run

[React and TypeScript](web/src) render a stream of status, approval, answer and timing events. [Django ASGI](agent/api.py) authenticates each run. The [agent loop](agent/engine.py) limits turns, time and tool calls. [MCP connectors](agent/connectors.py) recheck permissions and schemas at dispatch. The Windows [WebView2 shell](desktop/Relay.cs) uses the same interface and backend.

- [Architecture and sequence diagrams](ARCHITECTURE.md) explain the storage and approval boundaries.
- [Reproducible checks and timings](docs/benchmarks.md) separate tool overhead from model inference.
- [PostgreSQL and Docker](docs/operations.md) cover deployment, backups and recovery.
- [Security model](docs/security.md) covers data flow, trust boundaries and known limitations.

Relay source is available under the [MIT license](LICENSE). Third-party components and model weights retain their own licenses.
