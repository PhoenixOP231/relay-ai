# Relay architecture

```mermaid
flowchart TD
    SPA[React and TypeScript] -->|same origin session and CSRF| API[Django ASGI]
    API -->|owner scoped ORM| DB[(SQLite or PostgreSQL)]
    API -->|stream NDJSON| SPA
    API --> Engine[Bounded task loop]
    Engine -->|approval and audit| DB
    Engine -->|consented messages| Models[Provider adapters]
    Engine -->|optional loopback embeddings| Memory[Ollama]
    Engine --> Policy[Per-user allow and deny policy]
    Policy --> SDK[MCP Python SDK]
    SDK --> Builtin[Local utilities]
    SDK -->|approved preset| Process[stdio]
    SDK -->|pinned IP and TLS| Remote[Streamable HTTP]
```

One HTTP origin avoids cross-origin session handling. Django supplies authentication, CSRF, migrations, transactions and async streams. The database coordinates approval decisions across workers. Execution lives with the stream. Interrupted work must never automatically replay a write. Credentials use Fernet with a separate operator key. No generalized shell or code execution.

Local SQLite minimizes Windows setup. Production uses pooled PostgreSQL. A short bounded history and at most 100 explicit notes per user permit exact in-memory vector comparison. No external vector database or separate job broker is required for this scale. React/Vite builds static assets. A persistent ASGI process supports stream lifetimes and operator-controlled stdio child processes.

## A tool call from request to receipt

```mermaid
sequenceDiagram
    actor User
    participant UI as Workspace
    participant API as Django
    participant DB as Run store
    participant Model
    participant MCP as MCP client
    User->>UI: Send a task
    UI->>API: Task and selected profile
    API->>DB: Reserve one active run
    API->>MCP: Discover permitted tools
    API->>Model: Context and filtered schemas
    Model-->>API: Propose tool and arguments
    opt External tool
        API-->>UI: Show destination and arguments
        User->>UI: Approve or deny
        UI->>API: Decision for this run
        API->>DB: Record decision atomically
        break Denied or expired
            API-->>UI: Stop without dispatch
        end
    end
    API->>MCP: Recheck policy and schema, then invoke
    MCP-->>API: Tool result
    API-->>UI: Stream tool status and timing
    API->>Model: Include result in next turn
    Model-->>API: Answer chunks
    API-->>UI: Stream answer
    API->>DB: Save final state and metrics
```

The Windows CPU preview ships the same application and Qwen3 model as the full installer. The builder omits Ollama's GPU libraries when passed `--cpu-only`. Both builds share the Windows app ID and install location. Model blobs and runtime files stay outside Git.

## Execution contract

Before sending a task, the optional model discovery endpoint fetches metadata from fixed provider origins. It validates the authenticated request and enforces a separate quota. Ollama discovery accepts loopback hosts only. Credentials are stored only on profile save. Browser sessions use distinct cookie names for local SQLite and PostgreSQL so the workspaces can run side by side.

On Windows, Relay.exe hosts the existing React app in a WinForms WebView2 window. A named mutex keeps one window per workspace. Each port has its own WebView2 profile under `%LOCALAPPDATA%\Relay`. Top-level navigation stays on that workspace's loopback origin. User-initiated HTTP(S) links open externally after confirmation. The shell exposes no native bridge.

The hidden Python helper locks per port, checks local Qwen3 tool support, starts missing services and verifies database health. A private pipe passes the launch URL to the window. The client immediately removes the fragment containing a 256-bit random ticket. A CSRF-protected loopback POST consumes its hashed marker in the Windows user's local app data within 90 seconds. Existing app sessions keep their owner. Anonymous launches use a dedicated unprivileged account with an unusable password. Desktop mode is disabled in production.

The built-in desktop selection uses only `qwen3:1.7b` at the fixed Ollama loopback URL. It has no key, fallback or persisted model profile. Device settings live in local storage. A saved startup model is pinned by user, profile ID and revision. The default stays local. Memory settings stay in the database.

Standard ships the same CPU runtime without weights. An edition file controls whether the launcher requires Qwen3. The Desktop user can explicitly request a model through a CSRF-protected, rate-limited endpoint. It accepts only named models from a fixed list, sends the model ID to the private Ollama daemon on port 11435 and streams progress without passing through raw registry messages. It never accepts a registry URL, command or API key. The default Qwen3 option appears when its local manifest exists. The offline installer includes that manifest and its verified blobs.

Gemini Fast is an explicit, revision-bound Flash Lite choice derived from a Helium profile without configured prices or cost caps. The server maps the requested alias to a fixed model ID, keeps the key in its existing vault entry and excludes the derived model from automatic ranking. Helium keeps its own latency statistics. No request silently changes models. The Settings guide ships in the existing management bundle and works offline.

The per-user Windows installer uses Inno Setup and a fresh staging directory. Embedded Python loads only bundled libraries via python313._pth. Its presence selects the packaged SQLite workspace on 127.0.0.1:18766 and private Ollama on 127.0.0.1:11435. The launcher opens a Windows job for its own process tree. Closing the window releases the helper's stdin pipe and terminates the job. The development launchers continue using their original ports and persistent services.

The build selects application modules, compiled web assets, the Windows shell, Ollama binaries and only the blobs referenced by the pinned Qwen3 manifest. It verifies the model digests and the downloaded runtimes. Setup checks for WebView2 before running the bundled offline runtime installer. Django migrations and key generation run on the destination PC. Application data is excluded from the packaged files and uninstall list.

The offline VM test uses a blank virtual disk, a basic emulated display and no network adapter. The installer and test harness are on separate read-only media. Test telemetry leaves the guest through an emulated serial port. The Windows PowerShell harness checks gateways, elevation and the optional expected installer digest, then waits for a valid window handle before using UI Automation. It runs the bundled Python interpreter only after the agent responds, to inspect the SQLite result.

1. Django authenticates the request, verifies CSRF, enforces a byte ceiling and validates the profile revision. A transaction reserves one active run per user. The client receives NDJSON events with a chat identifier, run identifier, public status, tool results, approval requests, text and final metrics.
2. The SDK discovers enabled servers concurrently. Relay maps validated tools to run-local aliases, filters blocked names and selects at most 24 candidates. The model can choose multiple read-only built-ins in parallel. Fresh MCP sessions avoid pooling credentials across accounts. Discovery retries use jitter. A failed action is never automatically resent by the connector.
3. Sending to the displayed profile sets the sharing flag. A separate confirmation is optional. Auto ranking uses estimates, capability flags and up to 60 recent run outcomes. Auto selection and fallback require separate decisions. Text-only profiles skip discovery. Disabling model tools also applies to fallback. Documents use query-ranked excerpts, recent turns are bounded to 30 and older turns become extracts. Up to five matching opt-in notes use [loopback Ollama embeddings](https://docs.ollama.com/capabilities/embeddings) or lexical overlap. A requested review can use one separate, tool-free model context.
4. Every external call presents its server, destination and arguments. An atomic decision binds an approval UUID to a user and run. The connector rechecks policy and schema. A denied or unconfirmed external request stops that path. Runs have a 180-second deadline, a 90-second approval window within it, six model turns, at most five calls in a batch and twelve calls overall. The token and cost guard uses conservative serialized byte estimates and provider usage where available.
5. The ASGI producer listens for cancellation, stores tool statuses and terminal state and emits metering. User-facing output excludes private reasoning. Interrupted jobs retain checkpoints, not a resumable provider session.

## Technology choices

Used [Django 6.1](https://www.djangoproject.com/weblog/2026/aug/05/django-61-released/) and [ASGI streaming](https://docs.djangoproject.com/en/6.1/ref/request-response/), [official MCP Python SDK 2](https://py.sdk.modelcontextprotocol.io/v2/) and the [current MCP security guidance](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices). A small orchestration loop keeps activation, approval and billing in one code path. The [Node 24 LTS](https://nodejs.org/en/blog/release/v24.11.0) build uses [React](https://react.dev/versions) and [Vite](https://vite.dev/guide/). Native CSS handles responsive layouts and theme tokens. Markdown, code highlighting and secondary panels are lazy-loaded. A separate Next.js service, task broker and public serverless deployment would add operational requirements without simplifying the current stream.

Core framework licenses include BSD for Django and MIT for the MCP SDK, React and Vite. The full lockfiles specify transitive dependencies. Review those, bundled font licenses and provider terms before redistribution. Deployment guidance follows the [Django checklist](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/), [uv container guide](https://docs.astral.sh/uv/guides/integration/docker/) and [PostgreSQL container layout](https://github.com/docker-library/docs/tree/master/postgres).
