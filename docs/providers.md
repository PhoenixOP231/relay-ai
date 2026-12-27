# Model profiles

### Connect with one key

Open **Settings → Models → API key**. Choose your provider first, then paste the key in the password field. **Connect** asks the backend to read the selected provider's catalog without running inference. Relay recommends an ID only from that response and generates a profile name. Choose a model, review **Advanced settings** if needed and click **Save model**. Select that profile from the chat header. Saving is the first step that persists the new key. One provider's credential never authorizes a different provider.

Ollama is keyless. Connect lists local completion models, checks their capabilities and ranks those with tools first. On the [Windows desktop](windows.md), choose **Models → Local model** to connect to a running Ollama installation, download a library model or import a single GGUF file. Use **Enter model manually** when your API token cannot list models, a model is missing, or the provider returns an unusually large list. The custom compatible endpoint uses manual configuration. Catalog membership does not guarantee tool support, inference access or pricing. Disable tool calls for text-only models.

Catalog requests use the authenticated same-origin endpoint `POST /api/models`, limited to eight per minute per account. Only provider and optional key are accepted. Model metadata comes from [OpenAI](https://developers.openai.com/api/reference/resources/models/methods/list), [Anthropic](https://platform.claude.com/docs/en/api/models/list), [Gemini](https://ai.google.dev/api/models), [OpenRouter](https://openrouter.ai/docs/api/api-reference/models/list-models-user) or [local Ollama](https://docs.ollama.com/api/tags). Hosted discovery has been tested with controlled responses. Ollama discovery was tested against the local server.

### Chat settings

**Gemini Fast (Flash Lite)** uses the Helium connection's key for `gemini-flash-lite-latest` when selected. The original Helium model remains available. If you use custom pricing or a spending cap, configure Flash Lite as a separate profile so the price estimates stay model-specific. Access depends on the account. Helium uses minimal effort for the default setting with no temperature override. High effort remains selectable. See [Google's effort mapping](https://aistudio.google.com/docs/openai).

Select a saved provider in the header. Relay shows the provider and model by the composer. Sending shares the prompt and relevant context with that destination. Enable **Confirm each send to a saved model** in Settings for a separate confirmation. Auto routing, fallback and external tool actions still need approval.

**Settings → Chat → Startup model** applies the next time the workspace opens. It remembers a specific saved profile revision on this device. Editing or deleting that profile resets the startup choice to Tools only. Choose the updated profile again to restore it. Turn off **Let models use tools** for text-only chat without MCP discovery. Direct commands in Tools only still work.

### Model examples

Create one profile per model. Confirm tool support, set conservative limits and check current pricing. A saved profile does not confirm available quota or deployment region.

| Profile | Example model ID | API and settings |
| --- | --- | --- |
| OpenAI | [gpt-5.4-mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) | [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) with streaming usage, `store: false` and `max_completion_tokens`. The example accepts low, medium and high reasoning effort. |
| Anthropic | [claude-sonnet-4-6](https://platform.claude.com/docs/en/models/sonnet-4-6/overview) | [Messages](https://platform.claude.com/docs/en/api/messages/create) with [streaming tool blocks](https://platform.claude.com/docs/en/build-with-claude/streaming) and [effort](https://platform.claude.com/docs/en/build-with-claude/effort). [API version 2026-10-21](https://platform.claude.com/docs/en/api/migration-2026-10-21) removes temperature. |
| Gemini | [gemini-helium](https://ai.google.dev/gemini-api/docs/openai) | Google's documented OpenAI-compatible endpoint under `/v1beta/openai`. Its reasoning effort maps to Gemini thinking levels. Tool continuations can require [opaque signatures](https://ai.google.dev/gemini-api/docs/thought-signatures?generate-content=true#openai). |
| OpenRouter | [openai/gpt-5.4-mini](https://openrouter.ai/openai/gpt-5.4-mini) | [Streaming chat](https://openrouter.ai/docs/api-reference/streaming) with [reasoning](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens). OpenRouter is an intermediary and [routes to downstream providers](https://openrouter.ai/docs/guides/routing/provider-selection). The adapter disables fallback and requests parameter support and a data collection policy of `deny`. |
| Ollama | [qwen3:8b](https://registry.ollama.com/library/qwen3%3A8b) | Run a current Ollama server with the model installed and [chat compatibility](https://docs.ollama.com/api/openai-chat-completions) enabled. Keep default effort. |
| Compatible | Operator-supplied model ID | OpenAI-style `/chat/completions`, streaming text and optional function calls. Requires `max_tokens`, ordinary single-line JSON SSE frames, a finish reason and `[DONE]`. Keep default effort. |

Use an API key for each hosted provider. Ollama and compatible deployments can omit the key when the operator has secured the endpoint separately. Provider keys go in profile credentials only. Never put credentials in chat, a model ID or a URL.

## Operator settings

- `RELAY_OLLAMA_URL` defaults to `http://127.0.0.1:11434/v1`. The address is relative to the backend. Inside Docker, loopback is the container. Use a private, authenticated HTTPS gateway to connect across hosts.
- `RELAY_COMPATIBLE_URL` has no default. Set it to a trusted API base such as `https://model.example.org/v1` before adding a compatible profile.
- The service appends `/chat/completions` to both base URLs. HTTPS is required outside loopback. URL credentials, queries, fragments, redirects and proxy inheritance are disabled. A deployment administrator can redirect every profile using these endpoints. Restrict configuration access and reissue keys before changing destinations.
- Treat the configured model host as a trust boundary. Disable cloud forwarding at the Ollama host, restrict egress and do not expose shared internal models to untrusted accounts. The adapter rejects common cloud model suffixes. A local host can still proxy requests elsewhere.

## Budgets and privacy

A temperature between 0 and 1 can be supplied on compatible models with default effort. Leave it blank when uncertain. Custom effort and temperature together are rejected. Model IDs remain editable because account-specific deployments and new versions change. Providers enforce model-specific parameter and tool support.

Use input and output prices in USD per million tokens. A positive cost cap requires both values. A zero cap disables cost limiting. Confirm current rates for the selected model and region. Price-based limits are estimates. Caching, routing, tiered pricing, taxes, interrupted streams and missing usage can all change charges. Also set account-level limits and monitoring at the provider.

The ranking helper considers estimated prompt size, context, available budget, tool support, recent reliability, latency and configured prices. Longer prompts and task words such as “verify” and “compare” increase the preference for reliable reasoning profiles. This is a heuristic. Ranking performs no network requests and does not itself switch providers.

A hosted model can receive conversation context, enabled memory, attachments, tool definitions and returned data. Check the provider's retention policy before sending sensitive content. A provider setting such as `store: false` does not guarantee zero retention.

The adapter makes at most one retry per model request after HTTP 429, 500, 502, 503 or 504, before any streamed response. It adds jitter and honors numeric Retry-After values up to ten seconds. Longer or unrecognized delays stop the retry. A provider might bill a request even when it returns an error. Relay never automatically repeats partial streams or external tool actions. Structured reasoning fields stay private. Responses in plain content are displayed as model output, so use models that separate reasoning from final text. Invalid or truncated streams cannot release pending tool calls. Compatible endpoints must return uncompressed SSE.

## Testing

```powershell
uv run python -m unittest agent.test_providers -v
```

The default tests exercise HTTP requests and responses with an in-memory transport. An optional live smoke test sends a fixed “OK” prompt with no tools. Run only against an approved endpoint. This example assumes an installed local Ollama model.

```powershell
$env:RELAY_LIVE_PROVIDER = "ollama"
$env:RELAY_LIVE_MODEL = "qwen3:8b"
uv run python -m unittest agent.test_providers.LiveProviderTest -v
Remove-Item Env:RELAY_LIVE_PROVIDER, Env:RELAY_LIVE_MODEL
```

For hosted testing, provide `RELAY_LIVE_KEY` through a secret manager and choose the corresponding provider and model. Requests may incur charges. Unset all three test variables afterward to avoid running live traffic during ordinary tests.
