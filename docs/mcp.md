# Connecting MCP servers

Relay uses the [official Python SDK](https://py.sdk.modelcontextprotocol.io/client/transports/) with automatic protocol negotiation. The built-in client and server negotiate the [2026-07-28 specification](https://modelcontextprotocol.io/specification/2026-07-28/basic). Discovery opens a fresh connection, inspects supported capabilities and pages through tools, resources and prompts concurrently. A successful test checks discovery only. Each invocation reconnects, refreshes permissions and schemas and closes the connection afterward.

## Try it locally

Choose the built-in transport and leave target and token empty. The trusted server runs in process without network or filesystem access. Try these operations.

| Name | JSON arguments | Result |
| --- | --- | --- |
| `calculate` | `{"expression":"(4+2)*7"}` | 42 |
| `current_time` | `{}` | UTC timestamp |
| `analyze_text` | `{"text":"A short text"}` | Counts and frequent words |
| `read_resource` | `{"uri":"relay://utilities/guide"}` | Utility reference |
| `get_prompt` | `{"name":"review_document","arguments":{"focus":"dates"}}` | Review checklist |

Only listed resources and prompts are available through those two reserved names. Prompt messages are returned as text data regardless of their claimed role. Disable either wrapper to block that category. Tool discovery omits blocked tools during runs. The management test lists them so you can restore access.

## Operator configuration

Set environment variables **before** starting Relay. Both external transports deny all destinations by default. On Windows, run the following from the repository root with the virtual environment installed.

```powershell
$python = (Resolve-Path '.venv/Scripts/python.exe').Path
$env:MCP_STDIO_PRESETS = @{ utilities = @($python, '-m', 'agent.builtin') } | ConvertTo-Json -Compress
$env:MCP_HTTP_ENDPOINTS = 'https://api.githubcopilot.com/mcp/,https://mcp.tavily.com/mcp/'
```

In MCP servers, add a stdio connection with target `utilities`. Only the preset name is accepted. A fresh child process executes the fixed argument array without a shell. Stderr is discarded, and the SDK forwards its default environment subset. Use absolute executable paths and review all executable code and dependencies. Do not put credentials in arguments. A preset runs with the service account's privileges. An allowlist cannot sandbox it. Restrict the account, container mounts and egress independently. **Only staff accounts can select stdio presets.** Only expose shared, low-risk data this way.

For a filesystem and SQLite example, [reference.py](../examples/reference.py) exposes two fixed operations. Prepare an operator-owned directory of public data with a UTF-8 `handbook.md` and a closed, immutable `catalogue.sqlite3` database containing `books(title TEXT, author TEXT)`. Mount it read-only. Never use Relay's own database. Register the preset with the directory path as an operator-supplied argument.

```powershell
$env:MCP_STDIO_PRESETS = @{
  utilities = @($python, '-m', 'agent.builtin')
  library = @($python, '-m', 'examples.reference', (Join-Path $env:PUBLIC 'Library'))
} | ConvertTo-Json -Compress
```

Add stdio target `library`. Try `read_handbook` with no arguments and `find_books` with `{"author":"Jane Austen"}`. Neither accepts SQL or a file path. For containers, include the examples package in the image and use paths visible inside the container.

## Remote examples

Choose Streamable HTTP and supply one of the exact, comma-separated HTTPS endpoints from the operator configuration.

- [GitHub MCP](https://github.com/github/github-mcp-server) uses `https://api.githubcopilot.com/mcp/`. Supply a short-lived, fine-grained bearer token for just the intended repository with read-only permissions. Block unrelated operations and review the target repository and every argument before approving a call.
- [Tavily MCP](https://docs.tavily.com/documentation/mcp) uses `https://mcp.tavily.com/mcp/`. Where keyless search is available, leave the token blank. Search terms leave your machine. Keep them public, check usage limits and block other operations. Relay does not implement interactive OAuth or URL-based keys.

These are configuration examples. Provider availability and advertised schemas can change. The automated suite uses controlled endpoints with the actual SDK and sends no requests to third parties.

## Boundaries and troubleshooting

- Use canonical HTTPS URLs without query strings, fragments or embedded credentials. Relay disables environment proxies, redirects and compressed responses. It checks DNS results on each request, connects to a public IP and preserves the original TLS hostname. Enforce network egress policy outside the process as well.
- Discovery retries use jittered backoff. Calls never retry automatically in this connector. After a timeout, cancellation or lost response, verify the remote outcome before trying again.
- A server can expose up to eight pages and 128 entries per category. A discovery response must fit 262,144 characters. HTTP responses are capped at 1 MiB and returned tool text at 32,768 characters. Binary and empty responses are not treated as text confirmations.
- Tool schemas must be object schemas up to 8,192 serialized characters and 14 levels deep. Unsupported features include references, regex constraints, object-valued enums and constants, parameter-to-header mapping, unique-item checks and unevaluated-item or property validation. Unsupported tools are omitted. Names use ASCII letters, digits, dots, underscores or dashes up to 96 characters. Relay reserves `read_resource` and `get_prompt` for its wrappers and filters out resource URIs containing userinfo, queries or fragments. Relay suppresses third-party descriptions, validates arguments and declared structured output and does not grant server-initiated sampling, elicitation or filesystem roots.
- Treat every name, schema, document and returned value as untrusted. Protect secrets at the source and limit credentials to the smallest required scope. Redaction of literal bearer tokens cannot detect arbitrary encodings. A successful MCP response is a server assertion. Verify important changes independently.

Run `uv run python -m unittest agent.test_connectors` to test negotiation, real stdio, in-process Streamable HTTP, concurrent calls, disabled operations, cancellation, argument validation, DNS filtering, token routing, bad responses and the reference library.
