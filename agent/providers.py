"""Stateless provider boundary. Only operator-selected origins receive credentials."""

import asyncio
import json
import math
import os
import random
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx2 as httpx

from . import local_models

_BASES = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    "system_ollama": "http://127.0.0.1:11434/v1",
    "compatible": "",
}
_MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_./:+@-]{0,149}")
_PREFERRED = {
    "openai": "gpt-5.4-mini",
    "anthropic": "claude-sonnet-4-6",
    "gemini": "gemini-helium",
    "openrouter": "openai/gpt-5.4-mini",
    "compatible": "",
    "ollama": "",
    "system_ollama": "",
}


class ProviderError(RuntimeError):
    """A failure safe to disclose. Never include raw provider responses."""


class CatalogError(ProviderError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _endpoint(provider: str) -> str:
    if provider not in _BASES:
        raise ValueError("Unsupported model provider.")
    if provider == "system_ollama" and os.getenv("RELAY_MANAGED_OLLAMA") != "1":
        raise ValueError("Use the Relay desktop app to connect a separate Ollama installation.")
    base = _BASES[provider]
    if provider in ("compatible", "ollama"):
        base = os.getenv(f"RELAY_{provider.upper()}_URL", base)
        parts = urlsplit(base)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not parts.hostname
            or parts.username is not None
            or parts.fragment
            or parts.query
            or (parts.scheme != "https" and not (local and parts.scheme == "http"))
        ):
            raise ValueError("Set a valid operator API base URL. HTTP requires loopback.")
    return base.rstrip("/") + ("/messages" if provider == "anthropic" else "/chat/completions")


def validate_profile(config: dict) -> None:
    provider = config.get("provider", "")
    _endpoint(provider)
    model = config.get("model", "")
    if not _MODEL_ID.fullmatch(model):
        raise ValueError("Enter a model ID from your provider.")
    if provider in ("ollama", "system_ollama") and model.lower().endswith(("-cloud", ":cloud")):
        raise ValueError("Choose a model installed on the Ollama host.")
    key = config.get("key", "")
    if key and provider in ("ollama", "system_ollama"):
        raise ValueError("Local models do not use API keys.")
    if not key and provider not in ("ollama", "system_ollama", "compatible"):
        raise ValueError("An API key is required.")
    if not re.fullmatch(r"[!-~]{0,4096}", key):
        raise ValueError("Invalid API key format.")
    effort = config.get("effort", "default")
    temperature = config.get("temperature")
    if effort not in ("default", "low", "medium", "high"):
        raise ValueError("Choose a supported effort level.")
    if effort != "default":
        if provider in ("compatible", "ollama", "system_ollama"):
            raise ValueError("Use default effort for this provider.")
        if provider == "openai" and not model.startswith(("gpt-5", "gpt-6", "o3", "o4")):
            raise ValueError("Use default effort for this model.")
        if temperature is not None:
            raise ValueError("Leave temperature blank with custom effort.")
    if temperature is not None and not 0 <= temperature <= 1:
        raise ValueError("Temperature must be between 0 and 1.")
    if temperature is not None and provider == "anthropic":
        raise ValueError("Claude Messages no longer supports custom temperature.")
    for name in ("max_cost", "input_price", "output_price"):
        value = config.get(name, 0)
        if not math.isfinite(value) or value < 0:
            raise ValueError("Prices and spending limits must be finite and nonnegative.")
    if config.get("max_cost") and not (config.get("input_price") and config.get("output_price")):
        raise ValueError("Set both prices before enabling a cost cap.")


async def _metadata(client: httpx.AsyncClient, url: str, model: str = "") -> dict:
    method = "POST" if model else "GET"
    async with client.stream(method, url, json={"model": model} if model else None) as response:
        if response.status_code == 429:
            raise CatalogError("Provider rate limit reached. Try again later.", 429)
        if response.status_code in (400, 401, 403):
            raise CatalogError("Check the API key and its model-list permissions.", 400)
        if not response.is_success or response.headers.get("content-encoding", "identity") != "identity":
            raise CatalogError("The provider could not return its model list.")
        payload = bytearray()
        async for chunk in response.aiter_bytes():
            payload.extend(chunk)
            if len(payload) > 4_000_000:
                raise CatalogError("The provider catalog exceeds the response limit.")
        result = json.loads(payload)
        if not isinstance(result, dict) or "error" in result:
            raise CatalogError("The provider returned invalid model metadata.")
        return result


def valid_local_name(model) -> bool:
    """Allow library names and publisher/model tags, never custom registry hosts or cloud aliases."""
    return bool(
        isinstance(model, str)
        and len(model) <= 150
        and re.fullmatch(
            r"(?:[a-zA-Z0-9][\w-]*/)?[a-zA-Z0-9][\w.-]*(?::[a-zA-Z0-9][\w.-]*)?", model, re.ASCII
        )
        and ".." not in model
        and not model.lower().endswith(("-cloud", ":cloud"))
    )


async def pull_local(model: str) -> AsyncIterator[str]:
    """Only named library models on Relay's private desktop daemon. Never forward upstream text."""
    if not valid_local_name(model):
        raise ValueError("Unsupported model")
    try:
        await asyncio.to_thread(local_models.ensure_runtime)
        async with (
            asyncio.timeout(3600),
            httpx.AsyncClient(trust_env=False, timeout=120, follow_redirects=False) as client,
            client.stream(
                "POST", local_models.ollama_origin() + "/api/pull", json={"model": model, "stream": True}
            ) as response,
        ):
            response.raise_for_status()
            previous = ""
            async for line in response.aiter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if not isinstance(event, dict) or "error" in event:
                    break
                if event.get("status") == "success":
                    yield '{"status":"ready"}\n'
                    return
                total, done = event.get("total"), event.get("completed", 0)
                status = "Preparing model…"
                if isinstance(total, int) and isinstance(done, int) and total > 0:
                    status = f"Downloading layer · {min(100, max(0, done * 100 // total))}%"
                elif event.get("status") == "verifying sha256 digest":
                    status = "Checking download…"
                if status != previous:
                    yield json.dumps({"status": status}) + "\n"
                    previous = status
    except (TimeoutError, httpx.HTTPError, ValueError):
        pass
    yield (
        json.dumps(
            {"error": "Download interrupted. Check your connection and free disk space, then retry."}
        )
        + "\n"
    )


async def list_models(provider: str, key: str = "") -> dict:
    """Read catalog metadata only. Caller-supplied hosts and redirects are never accepted."""
    if not isinstance(provider, str) or provider not in _PREFERRED or not isinstance(key, str):
        raise ValueError("Invalid model discovery request.")
    base = _BASES[provider]
    headers = {"Accept-Encoding": "identity"}
    if provider == "compatible":
        base = _endpoint(provider).removesuffix("/chat/completions")
    if provider == "ollama":
        try:
            await asyncio.to_thread(local_models.ensure_runtime)
        except ValueError as exc:
            raise CatalogError(str(exc)) from None
    if provider in ("ollama", "system_ollama"):
        endpoint = _endpoint(provider)
        base = endpoint.removesuffix("/v1/chat/completions")
        if key or urlsplit(base).hostname not in ("localhost", "127.0.0.1", "::1") or base == endpoint:
            raise ValueError("Use a local Ollama /v1 endpoint without a key.")
        path = "/api/tags"
    else:
        if not re.fullmatch(r"[!-~]{1,4096}", key):
            raise ValueError("Enter a valid API key.")
        path = "/models"
        if provider == "anthropic":
            headers.update({"x-api-key": key, "anthropic-version": "2026-10-21"})
            path += "?limit=100&lifecycle[]=active"
        elif provider == "gemini":
            base = base.removesuffix("/openai")
            headers["x-goog-api-key"] = key
            path += "?pageSize=1000"
        else:
            headers["Authorization"] = f"Bearer {key}"
            if provider == "openrouter":
                path += "/user"
    candidates: dict[str, bool] = {}
    try:
        async with (
            asyncio.timeout(15),
            httpx.AsyncClient(
                timeout=8, headers=headers, trust_env=False, follow_redirects=False
            ) as client,
        ):
            if provider == "openrouter":
                auth = await _metadata(client, base + "/key")
                if not isinstance(auth.get("data"), dict) or not auth["data"]:
                    raise CatalogError("OpenRouter could not verify the key.", 400)
            result = await _metadata(client, base + path)
            rows = result["models" if provider in ("gemini", "ollama", "system_ollama") else "data"]
            if not isinstance(rows, list):
                raise CatalogError("The provider returned an invalid model list.")
            for row in rows:
                name = (
                    row.get("name", row.get("model", ""))
                    if provider in ("gemini", "ollama", "system_ollama")
                    else row.get("id")
                )
                if not isinstance(name, str) or (key and key in name):
                    continue
                if provider == "gemini":
                    name = name.removeprefix("models/")
                    if "generateContent" not in row.get("supportedGenerationMethods", []):
                        continue
                if not _MODEL_ID.fullmatch(name) or row.get("shutdown_date"):
                    continue
                if provider in ("openai", "gemini") and (
                    not name.startswith(("gpt-", "o3", "o4", "gemini-"))
                    or re.search(
                        r"image|audio|tts|realtime|transcrib|embedding|live|codex|deep-research", name
                    )
                ):
                    continue
                if provider in ("ollama", "system_ollama"):
                    if (
                        row.get("remote_host")
                        or row.get("remote_model")
                        or name.lower().endswith(("-cloud", ":cloud"))
                    ):
                        continue
                    info = await _metadata(client, base + "/api/show", name)
                    if (
                        info.get("remote_host")
                        or info.get("remote_model")
                        or "completion" not in info.get("capabilities", [])
                    ):
                        continue
                    candidates[name] = "tools" in info["capabilities"]
                elif provider == "openrouter":
                    candidates[name] = "tools" in row.get("supported_parameters", [])
                else:
                    candidates[name] = True
    except (TimeoutError, httpx.HTTPError):
        if provider in ("ollama", "system_ollama"):
            raise CatalogError("Cannot reach local Ollama. Start Ollama and try again.") from None
        raise CatalogError("Could not reach the provider. Try again later.") from None
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise CatalogError("The provider returned invalid model metadata.") from None
    models = sorted(candidates, key=lambda name: (not candidates[name], name != _PREFERRED[provider]))
    result = {"models": models, "recommended": models[0] if models else ""}
    if provider in ("ollama", "system_ollama", "openrouter"):
        result["tools"] = candidates
    return result


def rank(profiles: list[dict], prompt: str, needs_tools: bool) -> list[dict]:
    """Rank only a pre-authorized candidate set. The caller controls provider consent."""
    tokens = len(prompt.encode()) // 3 + 128
    complex_task = tokens > 1000 or bool(
        re.search(
            r"\b(compare|audit|research|analy[sz]e|plan|verify|then|debug)\b", prompt, re.IGNORECASE
        )
    )

    def score(p: dict) -> float:
        reliability = min(1, max(0, p.get("success_rate", 0.95)))
        cost = p.get("input_price", 0) * tokens + p.get("output_price", 0) * (
            1500 if complex_task else 300
        )
        latency = min(10, p.get("latency_ms", 1000) / 1000)
        reasoning = p.get("effort") in ("medium", "high")
        return (
            (6 if needs_tools or complex_task else 2) * reliability
            - math.log1p(cost / 1000) * (0.2 if complex_task else 0.5)
            - latency * (0.05 if complex_task else 0.3)
            + (0.8 if complex_task else -0.25) * reasoning
            - tokens / p["context"]
        )

    return sorted(
        (
            p
            for p in profiles
            if p["context"] > tokens and p["budget"] > tokens and (not needs_tools or p["tools"])
        ),
        key=score,
        reverse=True,
    )


def _claude_messages(messages: list[dict]) -> dict:
    history: list[dict] = []
    system = []
    for msg in messages:
        role, text = msg["role"], msg.get("content")
        if role == "system":
            system.append(msg["content"])
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": msg["tool_call_id"], "content": text}
            if history and history[-1]["role"] == "user":
                history[-1]["content"].append(block)
            else:
                history.append({"role": "user", "content": [block]})
        else:
            blocks = [{"type": "text", "text": text}] if text else []
            for call in msg.get("tool_calls", []):
                function = call["function"]
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": function["name"],
                        "input": json.loads(function["arguments"]),
                    }
                )
            history.append({"role": role, "content": blocks})
    return {"system": "\n\n".join(system), "messages": history}


def _request(config: dict, messages: list[dict], tools: list[dict], limit: int) -> tuple[dict, dict]:
    provider = "ollama" if config["provider"] == "system_ollama" else config["provider"]
    key = config.get("key", "")
    effort = config.get("effort", "default")
    headers = {"Accept": "text/event-stream", "Accept-Encoding": "identity"}
    body: dict = {"model": config["model"], "stream": True}
    if config.get("temperature") is not None:
        body["temperature"] = config["temperature"]
    if provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2026-10-21"})
        body.update(_claude_messages(messages), max_tokens=limit)
        if effort != "default":
            body["output_config"] = {"effort": effort}
        if tools:
            body["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
                for t in tools
            ]
    else:
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body["messages"] = messages
        body["max_completion_tokens" if provider in ("openai", "ollama") else "max_tokens"] = limit
        if provider in ("openai", "ollama", "gemini"):
            body["stream_options"] = {"include_usage": True}
        if provider == "openai":
            body["store"] = False
        if provider == "openrouter":
            body["provider"] = {
                "allow_fallbacks": False,
                "require_parameters": True,
                "data_collection": "deny",
            }
            if effort != "default":
                body["reasoning"] = {"effort": effort, "exclude": True}
        elif effort != "default":
            body["reasoning_effort"] = effort
        elif (
            provider == "gemini"
            and config["model"] == "gemini-helium"
            and config.get("temperature") is None
        ):
            # Helium's provider default is high. Keep explicit efforts and other models intact.
            body["reasoning_effort"] = "minimal"
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["inputSchema"],
                    },
                }
                for t in tools
            ]
    return headers, body


async def _events(response: httpx.Response) -> AsyncIterator[dict]:
    # Bound even an unterminated SSE line. No SDK-level retries after a partial response.
    if response.headers.get("content-encoding", "identity") != "identity":
        raise ProviderError("Unexpected provider response encoding.")
    size = 0
    async for line in response.aiter_lines(max_line_length=1_048_576):
        size += len(line) + 1
        if size > 8_000_000:
            raise ProviderError("Provider response exceeded the stream limit.")
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            return
        event = json.loads(data)
        if "error" in event or event.get("type") == "error":
            raise ProviderError("Provider reported a stream error.")
        if event.get("type") == "message_stop":
            return
        yield event
    raise ProviderError("Provider stream ended unexpectedly.")


@dataclass
class _Reply:
    """Keep partial function arguments private until the full response validates."""

    calls: dict[int, dict] = field(default_factory=dict)
    finish: str = ""
    usage: dict = field(default_factory=dict)
    has_text: bool = False
    unindexed: bool | None = None

    def _fragment(self, index: int, item: dict) -> None:
        if type(index) is not int or index not in range(64):
            raise ProviderError("Unexpected tool call index.")
        call = self.calls.setdefault(index, {"type": "call", "arguments": ""})
        function = item.get("function", item)
        if item.get("id"):
            call["id"] = item["id"]
        if function.get("name"):
            call["name"] = function["name"]
        call["arguments"] += function.get("arguments") or ""
        signature = item.get("extra_content", {}).get("google", {}).get("thought_signature")
        if signature and isinstance(signature, str):
            call["extra_content"] = {"google": {"thought_signature": signature}}

    def update(self, event: dict, claude: bool) -> str:
        if claude:
            kind = event["type"]
            delta = event.get("delta", {})
            if kind == "message_start":
                self.usage.update(event["message"].get("usage", {}))
            elif kind == "message_delta":
                self.usage.update(event.get("usage", {}))
                self.finish = delta["stop_reason"]
            elif kind == "content_block_start":
                block = event["content_block"]
                if block["type"] == "tool_use":
                    self._fragment(event["index"], block)
            elif kind == "content_block_delta":
                if delta["type"] == "input_json_delta":
                    self._fragment(event["index"], {"arguments": delta["partial_json"]})
                elif delta["type"] == "text_delta":
                    return delta["text"]
            return ""
        if event.get("usage"):
            usage = event["usage"]
            self.usage = {
                "input_tokens": usage["prompt_tokens"],
                "output_tokens": usage["completion_tokens"],
            }
        if not event.get("choices"):
            return ""
        choice = event["choices"][0]
        self.finish = choice.get("finish_reason") or self.finish
        delta = choice.get("delta") or {}
        for call in delta.get("tool_calls") or []:
            # Some compatible APIs stream calls with stable IDs but no numeric index.
            index = call.get("index")
            if self.unindexed is None:
                self.unindexed = index is None
            if self.unindexed != (index is None):
                raise ProviderError("Inconsistent tool call numbering.")
            if index is None:
                call_id = call.get("id")
                if not isinstance(call_id, str) or not call_id:
                    raise ProviderError("Missing tool call ID.")
                index = next(
                    (i for i, part in self.calls.items() if part["id"] == call_id), len(self.calls)
                )
            self._fragment(index, call)
        return delta.get("content") or delta.get("refusal") or ""

    def complete(self, tools: list[dict]) -> list[dict]:
        if self.finish not in ("tool_calls", "tool_use", "stop", "end_turn", "stop_sequence"):
            raise ProviderError("Model response incomplete. Check output limits or provider policy.")
        if not self.calls and (not self.has_text or self.finish in ("tool_use", "tool_calls")):
            raise ProviderError("Model returned no usable content.")
        results = []
        if self.usage:
            counts = self.usage["input_tokens"], self.usage["output_tokens"]
            if any(type(n) is not int or n < 0 for n in counts):
                raise ProviderError("Invalid model usage report.")
            results.append({"type": "usage", "input": counts[0], "output": counts[1]})
        seen: set[str] = set()
        for call in self.calls.values():
            if call["name"] not in {t["name"] for t in tools}:
                raise ProviderError("Model requested an unavailable tool.")
            if not isinstance(call["id"], str) or not call["id"].isprintable() or call["id"] in seen:
                raise ProviderError("Invalid or repeated tool call ID.")
            seen.add(call["id"])
            args = json.loads(call["arguments"] or "{}")
            if not isinstance(args, dict) or len(json.dumps(args, allow_nan=False)) > 100_000:
                raise ProviderError("Invalid tool arguments.")
            results.append({**call, "arguments": args})
        return results


async def _daily_quota(response: httpx.Response) -> bool:
    """Recognize a daily limit without exposing the provider's error body."""
    if response.headers.get("content-encoding", "identity") != "identity":
        return False
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk[: 16384 - len(body)])
        if len(body) >= 16384:
            break
    return bool(re.search(rb"per[ _-]?day|daily (?:quota|limit)|requests/day", body, re.IGNORECASE))


async def stream(
    config: dict, messages: list[dict], tools: list[dict], max_tokens: int
) -> AsyncIterator[dict]:
    validate_profile(config)
    if max_tokens <= 0 or max_tokens > min(config["context"], config["budget"]):
        raise ValueError("Invalid completion budget.")
    if tools and not config["tools"]:
        raise ValueError("This profile does not support tools.")
    if config["provider"] == "ollama":
        try:
            await asyncio.to_thread(local_models.ensure_runtime)
        except ValueError as exc:
            raise ProviderError(str(exc)) from None
    url = _endpoint(config["provider"])
    headers, body = _request(config, messages, tools, max_tokens)
    reply = _Reply()
    try:
        async with (
            asyncio.timeout(180),
            httpx.AsyncClient(
                # Busy hosted models and cold local runners can both take over a minute
                # to send headers. The run deadline still covers all turns and retries.
                timeout=httpx.Timeout(60, read=150, connect=8),
                trust_env=False,
                follow_redirects=False,
            ) as client,
        ):
            rate_limited = False
            for attempt in range(4):
                async with client.stream("POST", url, headers=headers, json=body) as response:
                    status = response.status_code
                    transient = status in (500, 502, 503, 504)
                    # Retry only explicit rejections, never an ambiguous read timeout.
                    # A temporary overload can be followed by a separate rate limit.
                    retry = status == 503 or (attempt == 0 and transient)
                    if status == 429:
                        if await _daily_quota(response):
                            raise ProviderError(
                                "Daily quota reached for this model (HTTP 429). "
                                "Choose another model from the model menu or wait for the quota to reset."
                            )
                        retry = not rate_limited
                        rate_limited = True
                    if attempt < 3 and retry:
                        delay = response.headers.get(
                            "Retry-After", "10" if status == 429 else str(2**attempt)
                        )
                        if re.fullmatch(r"[0-9]{1,2}", delay) and int(delay) <= (
                            60 if status == 429 else 10
                        ):
                            yield {"type": "status", "text": f"Provider busy (HTTP {status}). Retrying…"}
                            await asyncio.sleep(int(delay) + random.random() / 2)
                            continue
                    if transient:
                        raise ProviderError(
                            f"Model provider temporarily unavailable (HTTP {status}). "
                            "Wait a moment or select another model."
                        )
                    if status == 429:
                        raise ProviderError("Provider limit reached (HTTP 429). Check quota or wait.")
                    if not response.is_success:
                        raise ProviderError(f"Model endpoint returned HTTP {status}.")
                    async for event in _events(response):
                        text = reply.update(event, config["provider"] == "anthropic")
                        if text:
                            if not isinstance(text, str):
                                raise ProviderError("Unexpected model response format.")
                            reply.has_text = True
                            yield {"type": "delta", "text": text}
                    break
        for item in reply.complete(tools):
            yield item
    except (TimeoutError, httpx.TimeoutException):
        raise ProviderError(
            "Model provider timed out. Try a shorter request or another model."
        ) from None
    except httpx.HTTPError:
        raise ProviderError("Model connection failed. Check the endpoint and network.") from None
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        raise ProviderError("Invalid provider response.") from None
