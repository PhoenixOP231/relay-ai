# Verification and performance

The three measurements below answer different questions. These are individual local runs. Hardware, model warm-up, provider load and context size all affect latency.

## How much time does Relay spend on a tool-only request?

Run `uv run python checks/bench.py` after installing the locked dependencies. Four authenticated clients each send ten two-tool tasks to an isolated local workspace. This path does no model inference. The 40 tasks completed at 35.5 runs per second.

| Metric | Median | 95th percentile |
| --- | ---: | ---: |
| Request to first text | 79 ms | 142 ms |
| Complete request | 100 ms | 163 ms |
| Median tool time per request | 7 ms | 18 ms |

## Hosted model checks in 1.2.1

A live test with a single API key exercised catalog discovery, switching between two models, extracting a field, remembering a follow-up, calling the calculator through MCP, and answering from an attached text file. The latter four tasks on the second model completed in 0.73 to 2.25 seconds. The original model showed demand spikes, slow responses and a daily quota. Longer waits and bounded retries can recover some requests. They cannot guarantee availability. These measurements came from isolated test workspaces.

## Local models in 1.2.0

A Windows desktop test used SmolLM2 135M in three ways. The app downloaded it by library name, imported its 271 MB GGUF in an isolated workspace and connected to a separate Ollama service. Each connection produced a real chat response. The packaged app opened in Tools only without an Ollama child process. These checks used the packaged files on the host PC. Clean Windows 10 and 11 VM checks for 1.2.0 are pending.

## Earlier local model measurements

| Scenario | First text | Complete | Result |
| --- | ---: | ---: | --- |
| Recorded local demo, Qwen3 1.7B | 6.60 s | 7.00 s | 18 × 24 → 432 seats |
| Isolated CPU preview payload, Qwen3 1.7B | 17.33 s | 18.17 s | 1,487 × 93 → 138,291 |
| Standard after an in-app Qwen3 1.7B download, CPU | 20.41 s | 21.64 s | 1,487 × 93 → 138,291 |

All three runs recorded a successful Workspace calculator call. The second used the bundled runtime and Ollama reported zero VRAM in use. The third began with an empty model directory. An explicit download through the UI installed the model before measurement. The recording shortens the wait for readability. These samples do not estimate hosted API performance.

## What was checked?

- The Django suite ran 56 tests. 55 passed and the optional live-provider check was skipped. The integration suite covers run ownership, approvals, cancellation, model routing, download restrictions, GGUF transfer validation and tool execution.
- Chromium at 1280 px and Firefox at 390 px passed the workspace scenario, including UTC lookup, a streamed tool call without a numeric index, signature forwarding, and controlled provider failures. The fixture simulates HTTP errors without a paid key.
- Ruff, mypy, frontend lint and the production web build passed.
- Previous full installer builds passed offline installation checks on Windows 10 and 11. Both preview installers also passed clean, disconnected Windows 11 Enterprise LTSC tests under a standard user. Each guest had 6 GiB RAM, basic graphics, no Python or Ollama and a verified installer hash. Both returned 138,291 via MCP and retained history after relaunch. Standard opened both setup screens with an empty model catalog and passed a cold restart without installation media. Offline CPU loaded Qwen3 with zero VRAM. A cold restart check for Offline CPU and Windows 10 testing of these exact previews remain pending.

## Run the checks

From a [source checkout](../README.md#run-from-source) with the web build complete, run

```sh
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py test
uv run ruff check agent relay checks examples manage.py
uv run ruff format --check agent relay checks examples manage.py
uv run mypy agent relay checks examples
npm --prefix web run lint
uv run playwright install chromium firefox
uv run python checks/workspace.py
uv run python checks/bench.py
```

The [workflow template](../checks/verify.yml.example) includes dependency audits and a Docker Compose health check. To enable GitHub Actions, place it at `.github/workflows/verify.yml`. [Provider tests](providers.md) explain the optional live check.
