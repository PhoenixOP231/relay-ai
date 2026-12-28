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

The Windows installer includes a CPU Ollama runtime and no model weights. It uses the same app ID and location as previous releases. Models and runtime files stay outside Git.

## Execution contract

The Windows acceptance harness runs inside a disposable guest. Each installer starts on its own copy-on-write disk based on an untouched Windows installation. The guest checks the installer checksum and network isolation. Standard exercises the setup choices and calls the calculator with no model. The legacy Offline CPU preview runs the same calculation through Qwen3 and checks GPU memory use. Both paths verify the MCP event in the guest database and reopen the desktop shortcut to check history.

Before sending a task, the optional model discovery endpoint fetches metadata from fixed provider origins. It validates the authenticated request and enforces a separate quota. Ollama discovery accepts loopback hosts only. Credentials are stored only on profile save. A saved-key lookup uses the signed-in user's profile ID and revision. Relay checks both again on save and restricts reuse to a new profile at the same provider. The browser receives model metadata only. Browser sessions use distinct cookie names for local SQLite and PostgreSQL so the workspaces can run side by side.

On Windows, Relay.exe hosts the existing React app in a WinForms WebView2 window. A named mutex keeps one window per workspace. Each port has its own WebView2 profile under `%LOCALAPPDATA%\Relay`. Top-level navigation stays on that workspace's loopback origin. User-initiated HTTP(S) links open externally after confirmation. The shell exposes no native bridge.

The hidden Python helper locks per port, starts the database and application as needed and verifies database health. One Python process runs Django migrations and serves the ASGI application. A private pipe passes the launch URL to the window. The client immediately removes the fragment containing a 256-bit random ticket. A CSRF-protected loopback POST consumes its hashed marker in the Windows user's local app data within 90 seconds. Existing app sessions keep their owner. Anonymous launches use a dedicated unprivileged account with an unusable password. Desktop mode is disabled in production.

Relay starts in Tools only unless the user has explicitly chosen a saved profile. The startup choice is pinned by user, profile ID and revision. Device settings live in local storage. Memory settings stay in the database.

Discovery, downloads, imports and local inference start the packaged Ollama service on demand. The Desktop account can also connect to an existing installation on port 11434. Local library downloads accept validated names and tags. Relay keeps registry URLs and commands out of the request and streams progress to the client.

Desktop GGUF imports use a CSRF-protected loopback upload in sequential chunks of up to 2 MB. The server chooses a temporary path, validates the file signature and free space, hashes the file and registers it with Ollama by digest. The original stays untouched. Imported models receive a digest suffix and their chat and tool capabilities come from Ollama. The launcher cleans abandoned transfers on startup.

Only saved model profiles appear alongside Tools only and Auto route. Relay sends the selected profile revision with each run. A standalone UTC clock lookup can run directly on the enabled built-in server when tools are on. Other model requests use the normal agent loop. The Settings guide works offline.

The stream parser matches tool fragments by numeric index or stable call ID. It keeps opaque provider signatures for the next turn and rejects ambiguous fragments before execution. When a summary would exceed the remaining token reservation, Relay can display verified built-in results directly. External actions still require approval.

Provider reads allow 150 seconds within the overall 180-second task deadline. Explicit HTTP 503 rejections can retry up to three times with backoff and jitter. A rate limit can trigger one pause, including after a service rejection. The total stays capped at four attempts per turn. An ambiguous read timeout ends the generation without replay. Idle status messages update every ten seconds while waiting. A failed summary can show completed built-in results without rerunning tools or reporting the failed task as complete.

The per-user Windows installer uses Inno Setup and a fresh staging directory. Embedded Python loads only bundled libraries via python313._pth. Its presence selects the packaged SQLite workspace on 127.0.0.1:18766 and private Ollama on 127.0.0.1:11435. The launcher opens a Windows job for its own process tree. Closing the window releases the helper's stdin pipe and terminates the job. The development launchers continue using their original ports and persistent services.

The build selects application modules, compiled web assets, the Windows shell, and Ollama binaries. It verifies pinned runtime downloads. Setup checks for WebView2 before running the bundled offline runtime installer. Django migrations and key generation run on the destination PC. Application data is excluded from the packaged files and uninstall list.

The offline VM test uses a blank virtual disk, a basic emulated display and no network adapter. The installer and test harness are on separate read-only media. Test telemetry leaves the guest through an emulated serial port. The Windows PowerShell harness checks gateways, elevation and the optional expected installer digest, then waits for a valid window handle before using UI Automation. It runs the bundled Python interpreter only after the agent responds, to inspect the SQLite result.

1. Django authenticates the request, verifies CSRF, enforces a byte ceiling and validates the profile revision. A transaction reserves one active run per user. The client receives NDJSON events with a chat identifier, run identifier, public status, tool results, approval requests, text and final metrics.
2. The SDK discovers enabled servers concurrently. Relay maps validated tools to run-local aliases, filters blocked names and selects at most 24 candidates. The model can choose multiple read-only built-ins in parallel. Fresh MCP sessions avoid pooling credentials across accounts. Discovery retries use jitter. A failed action is never automatically resent by the connector.
3. Sending to the displayed profile sets the sharing flag. A separate confirmation is optional. Auto ranking uses estimates, capability flags and up to 60 recent run outcomes. Auto selection and fallback require separate decisions. Text-only profiles skip discovery. Disabling model tools also applies to fallback. Documents use query-ranked excerpts, recent turns are bounded to 30 and older turns become extracts. Up to five matching opt-in notes use [loopback Ollama embeddings](https://docs.ollama.com/capabilities/embeddings) or lexical overlap. A requested review can use one separate, tool-free model context.
4. Every external call presents its server, destination and arguments. An atomic decision binds an approval UUID to a user and run. The connector rechecks policy and schema. A denied or unconfirmed external request stops that path. Runs have a 180-second deadline, a 90-second approval window within it, six model turns, at most five calls in a batch and twelve calls overall. The token and cost guard uses conservative serialized byte estimates and provider usage where available.
5. The ASGI producer listens for cancellation, stores tool statuses and terminal state and emits metering. User-facing output excludes private reasoning. Interrupted jobs retain checkpoints, not a resumable provider session.

## Technology choices

Used [Django 6.1](https://www.djangoproject.com/weblog/2026/aug/05/django-61-released/) and [ASGI streaming](https://docs.djangoproject.com/en/6.1/ref/request-response/), [official MCP Python SDK 2](https://py.sdk.modelcontextprotocol.io/v2/) and the [current MCP security guidance](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices). A small orchestration loop keeps activation, approval and billing in one code path. The [Node 24 LTS](https://nodejs.org/en/blog/release/v24.11.0) build uses [React](https://react.dev/versions) and [Vite](https://vite.dev/guide/). Native CSS handles responsive layouts and theme tokens. Markdown, code highlighting and secondary panels are lazy-loaded. A separate Next.js service, task broker and public serverless deployment would add operational requirements without simplifying the current stream.

Core framework licenses include BSD for Django and MIT for the MCP SDK, React and Vite. The full lockfiles specify transitive dependencies. Review those, bundled font licenses and provider terms before redistribution. Deployment guidance follows the [Django checklist](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/), [uv container guide](https://docs.astral.sh/uv/guides/integration/docker/) and [PostgreSQL container layout](https://github.com/docker-library/docs/tree/master/postgres).
