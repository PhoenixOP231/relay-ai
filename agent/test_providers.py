"""Exercise the real wire adapters with an in-memory HTTP transport."""

import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx2 as httpx
from django.apps import apps
from django.test import Client, TestCase

from .providers import (
    CatalogError,
    ProviderError,
    list_models,
    pull_local,
    rank,
    stream,
    validate_profile,
)

PROFILE = {
    "provider": "openai",
    "model": "gpt-5.4-mini",
    "key": "test-only",
    "context": 8192,
    "budget": 4096,
    "tools": True,
    "effort": "medium",
}
MESSAGES = [{"role": "system", "content": "Use tools."}, {"role": "user", "content": "Time?"}]
TOOLS = [{"name": "clock", "description": "UTC", "inputSchema": {"type": "object"}}]


def frame(delta=None, finish=None):
    return {"choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}]}


def sse(*events, done=True):
    data = ": keepalive\r\n\r\n" + "".join(f"data: {json.dumps(event)}\r\n\r\n" for event in events)
    return httpx.Response(200, text=data + ("data: [DONE]\n\n" if done else ""))


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def transport(self, *responses):
        self.sent: list[httpx.Request] = []
        replies = iter(responses)

        def handler(request):
            self.sent.append(request)
            return next(replies)

        original = httpx.AsyncClient

        def client(**kwargs):
            return original(**kwargs, transport=httpx.MockTransport(handler))

        return patch("agent.providers.httpx.AsyncClient", client)

    async def collect(self, *responses, profile=PROFILE, messages=MESSAGES):
        with self.transport(*responses):
            return [item async for item in stream(profile, messages, TOOLS, 200)]

    async def test_private_ollama_download_and_error_redaction(self):
        from .providers import valid_local_name

        for valid in ["smollm2:135m", "publisher/custom-chat:v2.1", "gemma3"]:
            self.assertTrue(valid_local_name(valid))
        for invalid in [
            "registry.example/name",
            "https://host/model",
            "../path",
            "foo:cloud",
            "bad path",
            "model-cloud",
            None,
        ]:
            self.assertFalse(valid_local_name(invalid))
        progress = '{"total": 20, "completed": 5}\n{"status": "success"}\n'
        with self.transport(httpx.Response(200, text=progress)):
            events = [json.loads(line) async for line in pull_local("qwen3:1.7b")]
            self.assertIn("25%", events[0]["status"])
            self.assertEqual(events[-1]["status"], "ready")
            request = self.sent[0]
            self.assertEqual(str(request.url), "http://127.0.0.1:11435/api/pull")
            self.assertEqual(json.loads(request.content), {"model": "qwen3:1.7b", "stream": True})
            self.assertNotIn("authorization", request.headers)
        with self.transport(httpx.Response(200, json={"error": "private upstream detail"})):
            errors = [line async for line in pull_local("qwen3:1.7b")]
            self.assertIn("error", json.loads(errors[-1]))
            self.assertNotIn("private upstream detail", "".join(errors))

    async def test_catalog_credentials_and_filters(self):
        for provider, model, host, credential in [
            ("openai", "gpt-5.4-mini", "api.openai.com", "authorization"),
            ("anthropic", "claude-sonnet-4-6", "api.anthropic.com", "x-api-key"),
            ("gemini", "gemini-helium", "generativelanguage.googleapis.com", "x-goog-api-key"),
        ]:
            data: dict = {"data": [{"id": model}, {"id": "test-only"}, {"id": "invalid id"}]}
            if provider == "gemini":
                data = {
                    "models": [
                        {"name": "models/" + model, "supportedGenerationMethods": ["generateContent"]},
                        {
                            "name": "models/gemini-embedding",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                    ]
                }
            with self.transport(httpx.Response(200, json=data)):
                result = await list_models(provider, "test-only")
            self.assertEqual(result, {"models": [model], "recommended": model})
            (request,) = self.sent
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, host)
            self.assertNotIn("test-only", str(request.url))
            self.assertIn("test-only", request.headers[credential])

    async def test_openrouter_key_and_priority(self):
        with (
            self.transport(httpx.Response(401, text="test-only")),
            self.assertRaises(CatalogError) as err,
        ):
            await list_models("openrouter", "test-only")
        self.assertNotIn("test-only", str(err.exception))
        self.assertEqual(err.exception.status, 400)
        self.assertEqual([req.url.path for req in self.sent], ["/api/v1/key"])
        with self.transport(
            httpx.Response(200, json={"data": {"usage": 0}}),
            httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "other/text"},
                        {"id": "other/tools", "supported_parameters": ["tools"]},
                    ]
                },
            ),
        ):
            self.assertEqual(
                (await list_models("openrouter", "test-only"))["recommended"], "other/tools"
            )
        self.assertEqual([req.url.path for req in self.sent], ["/api/v1/key", "/api/v1/models/user"])

    async def test_local_catalog_checks_metadata_only(self):
        tags = {
            "models": [
                {"name": "text:latest"},
                {"name": "remote:cloud"},
                {"name": "alias:latest"},
                {"name": "embed:latest"},
                {"name": "local:latest"},
            ]
        }
        with (
            patch.dict(os.environ, RELAY_OLLAMA_URL="http://127.0.0.1:11434/v1"),
            self.transport(
                httpx.Response(200, json=tags),
                httpx.Response(200, json={"capabilities": ["completion"]}),
                httpx.Response(200, json={"capabilities": ["completion"], "remote_host": "example.org"}),
                httpx.Response(200, json={"capabilities": ["embedding"]}),
                httpx.Response(200, json={"capabilities": ["completion", "tools"]}),
            ),
        ):
            self.assertEqual(
                await list_models("ollama"),
                {
                    "models": ["local:latest", "text:latest"],
                    "recommended": "local:latest",
                    "tools": {"local:latest": True, "text:latest": False},
                },
            )
        self.assertEqual([r.url.path for r in self.sent], ["/api/tags"] + ["/api/show"] * 4)
        self.assertTrue(all("authorization" not in r.headers for r in self.sent))

    async def test_compatible_catalog_uses_only_operator_endpoint(self):
        with (
            patch.dict(os.environ, RELAY_COMPATIBLE_URL="https://model.example.org/v1"),
            self.transport(httpx.Response(200, json={"data": [{"id": "my-model"}]})),
        ):
            self.assertEqual((await list_models("compatible", "test-only"))["models"], ["my-model"])
        self.assertEqual(str(self.sent[0].url), "https://model.example.org/v1/models")

    async def test_catalog_boundaries(self):
        for provider, key in [("compatible", "test-only"), ("openai", ""), ("ollama", "test-only")]:
            with self.assertRaises(ValueError):
                await list_models(provider, key)
        for status in (302, 429, 503):
            with (
                self.transport(httpx.Response(status, text="test-only")),
                self.assertRaises(CatalogError) as err,
            ):
                await list_models("openai", "test-only")
            self.assertNotIn("test-only", str(err.exception))
            self.assertEqual(err.exception.status, 429 if status == 429 else 502)
            self.assertEqual(len(self.sent), 1)

    async def test_openai_family_streams(self):
        cases = [
            ("openai", "gpt-5.4-mini", "api.openai.com", "medium"),
            ("openrouter", "openai/gpt-5.4-mini", "openrouter.ai", "medium"),
            ("gemini", "gemini-helium", "generativelanguage.googleapis.com", "medium"),
            ("ollama", "qwen3:8b", "127.0.0.1", "default"),
            ("system_ollama", "smollm2:135m", "127.0.0.1", "default"),
            ("compatible", "user-defined", "model.example.org", "default"),
        ]
        with patch.dict(
            os.environ,
            RELAY_MANAGED_OLLAMA="1",
            RELAY_COMPATIBLE_URL="https://model.example.org/v1",
            RELAY_OLLAMA_URL="http://127.0.0.1:11434/v1",
        ):
            for provider, model, hostname, effort in cases:
                with self.subTest(provider=provider):
                    events = await self.collect(
                        sse(
                            frame({"reasoning": "private", "content": "Hi"}),
                            frame({"content": "!"}, "stop"),
                            {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 6}},
                        ),
                        profile={
                            **PROFILE,
                            "provider": provider,
                            "model": model,
                            "effort": effort,
                            "key": "" if provider.endswith("ollama") else "test-only",
                        },
                    )
                    self.assertEqual(
                        events,
                        [
                            {"type": "delta", "text": "Hi"},
                            {"type": "delta", "text": "!"},
                            {"type": "usage", "input": 12, "output": 6},
                        ],
                    )
                    (request,) = self.sent
                    self.assertEqual(request.url.host, hostname)
                    if provider.endswith("ollama"):
                        self.assertNotIn("Authorization", request.headers)
                    else:
                        self.assertEqual(request.headers["Authorization"], "Bearer test-only")
                    body = json.loads(request.content)
                    self.assertNotIn(PROFILE["key"], str(body))
                    self.assertEqual(body["tools"][0]["function"]["name"], "clock")
                    self.assertEqual(body.get("max_tokens", body.get("max_completion_tokens")), 200)
                    if provider == "openrouter":
                        self.assertFalse(body["provider"]["allow_fallbacks"])
                        self.assertTrue(body["reasoning"]["exclude"])
                    if provider in ("openai", "gemini"):
                        self.assertTrue(body["stream_options"]["include_usage"])
                        self.assertEqual(body["reasoning_effort"], "medium")

    async def test_minimal_effort_is_specific_to_default_helium(self):
        for model, effort, expected in (
            ("gemini-helium", "default", "minimal"),
            ("gemini-helium", "high", "high"),
            ("gemini-4-neon", "default", None),
            ("gemini-flash-lite-latest", "default", None),
        ):
            profile = {**PROFILE, "provider": "gemini", "model": model, "effort": effort}
            await self.collect(sse(frame({"content": "ok"}, "stop")), profile=profile)
            self.assertEqual(json.loads(self.sent[0].content).get("reasoning_effort"), expected)

    async def test_id_only_tool_calls_keep_arguments_and_signatures(self):
        signature = {"google": {"thought_signature": "opaque"}}
        a = {"id": "a", "type": "function", "function": {"name": "clock", "arguments": "{}"}}
        b = {"id": "b", "function": {"name": "clock", "arguments": "{"}}
        events = await self.collect(
            sse(
                frame({"tool_calls": [{**a, "extra_content": signature}, b]}),
                frame({"tool_calls": [{"id": "b", "function": {"arguments": "}"}}]}),
                frame(finish="stop"),
            ),
            profile={**PROFILE, "provider": "gemini", "model": "gemini-helium"},
        )
        self.assertEqual(events[0]["extra_content"], signature)
        self.assertEqual([(e["id"], e["arguments"]) for e in events], [("a", {}), ("b", {})])
        for calls in ([a, {"function": {"arguments": "}"}}], [a, {**b, "index": 0}], [a, a]):
            with self.assertRaises(ProviderError):
                await self.collect(sse(frame({"tool_calls": calls}, "stop")))

    async def test_interleaved_calls_and_signature(self):
        signature = {"google": {"thought_signature": "opaque"}}
        events = await self.collect(
            sse(
                frame(
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "a",
                                "function": {"name": "clock", "arguments": "{"},
                                "extra_content": signature,
                            },
                            {"index": 1, "id": "b", "function": {"name": "clock", "arguments": "{}"}},
                        ]
                    }
                ),
                frame({"tool_calls": [{"index": 0, "function": {"arguments": "}"}}]}, "tool_calls"),
            ),
            profile={**PROFILE, "provider": "gemini", "model": "gemini-helium"},
        )
        self.assertEqual(events[0]["extra_content"], signature)
        self.assertEqual([(e["id"], e["arguments"]) for e in events], [("a", {}), ("b", {})])

    async def test_claude_parallel_results_and_fragmented_json(self):
        messages = [
            *MESSAGES,
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": i, "function": {"name": "clock", "arguments": "{}"}} for i in ["a", "b"]
                ],
            },
            {"role": "tool", "tool_call_id": "a", "content": "noon"},
            {"role": "tool", "tool_call_id": "b", "content": "midnight"},
        ]
        events = await self.collect(
            sse(
                {
                    "type": "message_start",
                    "message": {"usage": {"input_tokens": 21, "output_tokens": 1}},
                },
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "thinking_delta", "thinking": "private"},
                },
                {
                    "type": "content_block_start",
                    "index": 1,
                    "content_block": {"type": "tool_use", "id": "c", "name": "clock", "input": {}},
                },
                *(
                    {
                        "type": "content_block_delta",
                        "index": 1,
                        "delta": {"type": "input_json_delta", "partial_json": part},
                    }
                    for part in ["{", "}"]
                ),
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": "tool_use"},
                    "usage": {"output_tokens": 7},
                },
                {"type": "message_stop"},
                done=False,
            ),
            profile={**PROFILE, "provider": "anthropic", "model": "claude-sonnet-4-6"},
            messages=messages,
        )
        self.assertEqual(
            events,
            [
                {"type": "usage", "input": 21, "output": 7},
                {"type": "call", "id": "c", "name": "clock", "arguments": {}},
            ],
        )
        (request,) = self.sent
        self.assertEqual(request.headers["x-api-key"], "test-only")
        self.assertEqual(request.headers["anthropic-version"], "2026-10-21")
        body = json.loads(request.content)
        self.assertEqual(body["system"], "Use tools.")
        self.assertEqual(body["output_config"], {"effort": "medium"})
        self.assertEqual([b["tool_use_id"] for b in body["messages"][-1]["content"]], ["a", "b"])

    async def test_bad_or_truncated_responses_do_not_return_tools(self):
        item = {"index": 0, "id": "a", "function": {"name": "clock", "arguments": "{}"}}
        for response in (
            sse(frame({"tool_calls": [item]}, "tool_calls"), done=False),
            sse(frame({"tool_calls": [item]}, "length")),
            sse(frame({"tool_calls": [item, {**item, "index": 1}]}, "tool_calls")),
            sse(frame({"tool_calls": [{**item, "function": {"name": "unknown"}}]}, "tool_calls")),
            sse(
                frame(
                    {"tool_calls": [{**item, "function": {"name": "clock", "arguments": "["}}]},
                    "tool_calls",
                )
            ),
            sse({"error": {"message": "test-only"}}),
            httpx.Response(200, text="data: {test-only}\n"),
            httpx.Response(307, headers={"Location": "https://other.example/"}),
            httpx.Response(401, text="test-only"),
        ):
            with self.assertRaises(ProviderError) as caught:
                await self.collect(response)
            self.assertNotIn("test-only", str(caught.exception))
            self.assertEqual(len(self.sent), 1)

    async def test_rate_limit_once(self):
        with patch("agent.providers.asyncio.sleep", new_callable=AsyncMock) as sleep:
            result = await self.collect(
                httpx.Response(429, headers={"Retry-After": "1"}), sse(frame({"content": "ok"}, "stop"))
            )
            sleep.assert_awaited_once()
            self.assertEqual(result[0]["type"], "status")
            self.assertEqual(result[-1]["text"], "ok")
            self.assertEqual(len(self.sent), 2)

    async def test_daily_quota_never_retries_or_discloses_provider_body(self):
        for reason in ("RequestsPerDayPerProjectPerModel", "daily limit", "per day"):
            error = [{"error": {"message": "private detail " + reason}}]
            with self.assertRaisesRegex(ProviderError, "Daily quota") as caught:
                await self.collect(httpx.Response(429, json=error))
            self.assertNotIn("private detail", str(caught.exception))
            self.assertEqual(len(self.sent), 1)

    async def test_rate_limit_after_overload_honors_delay_once(self):
        with (
            patch("agent.providers.asyncio.sleep", new_callable=AsyncMock) as sleep,
            patch("agent.providers.random.random", return_value=0),
        ):
            with self.assertRaisesRegex(ProviderError, "HTTP 429"):
                await self.collect(
                    httpx.Response(503),
                    httpx.Response(429, headers={"Retry-After": "32"}),
                    httpx.Response(429),
                )
            self.assertEqual([call.args[0] for call in sleep.await_args_list], [1, 32])
            self.assertEqual(len(self.sent), 3)

    async def test_transient_provider_failure_retries_before_streaming(self):
        for status in (500, 502, 503, 504):
            with (
                self.subTest(status=status),
                patch("agent.providers.asyncio.sleep", new_callable=AsyncMock),
            ):
                result = await self.collect(
                    httpx.Response(status), sse(frame({"content": "ok"}, "stop"))
                )
                self.assertEqual(result[0]["type"], "status")
                self.assertEqual(result[-1]["text"], "ok")
                self.assertEqual(len(self.sent), 2)
                attempts = 4 if status == 503 else 2
                with self.assertRaisesRegex(ProviderError, f"HTTP {status}"):
                    await self.collect(*(httpx.Response(status) for _ in range(attempts)))
                self.assertEqual(len(self.sent), attempts)
        with self.assertRaisesRegex(ProviderError, "HTTP 503"):
            await self.collect(httpx.Response(503, headers={"Retry-After": "60"}))
        self.assertEqual(len(self.sent), 1)
        with self.assertRaises(ProviderError):
            await self.collect(sse(frame({"content": "partial"}), done=False))
        self.assertEqual(len(self.sent), 1)

    async def test_busy_model_backs_off_then_completes(self):
        with (
            patch("agent.providers.asyncio.sleep", new_callable=AsyncMock) as sleep,
            patch("agent.providers.random.random", return_value=0),
        ):
            result = await self.collect(
                httpx.Response(503),
                httpx.Response(503),
                httpx.Response(503),
                sse(frame({"content": "ready"}, "stop")),
            )
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [1, 2, 4])
        self.assertEqual(result[-1], {"type": "delta", "text": "ready"})
        self.assertEqual(len({request.content for request in self.sent}), 1)

    async def test_read_timeout_does_not_replay_the_prompt(self):
        with (
            patch.object(httpx.AsyncClient, "send", side_effect=httpx.ReadTimeout("private")) as send,
            self.assertRaisesRegex(ProviderError, "provider timed out"),
        ):
            await self.collect()
        send.assert_awaited_once()
        timeout = send.call_args.kwargs["request"].extensions["timeout"]
        self.assertEqual(timeout["read"], 150)
        self.assertEqual(timeout["connect"], 8)

    def test_validation(self):
        with self.assertRaises(ValueError):
            validate_profile({**PROFILE, "provider": "anthropic", "effort": "default", "temperature": 0})
        for change in (
            {"key": "a\nb"},
            {"key": ""},
            {"temperature": 0.5},
            {"max_cost": 1},
            {"input_price": float("nan")},
            {"provider": "bogus"},
            {"effort": "bogus"},
        ):
            with self.assertRaises(ValueError):
                validate_profile({**PROFILE, **change})
        profile = {**PROFILE, "provider": "compatible", "effort": "default"}
        for base in ("http://external.example", "https://a:b@external.example", "file:///tmp", ""):
            with patch.dict(os.environ, RELAY_COMPATIBLE_URL=base), self.assertRaises(ValueError):
                validate_profile(profile)

    def test_rank(self):
        fast = {**PROFILE, "effort": "default", "latency_ms": 70, "output_price": 1}
        reliable = {**PROFILE, "latency_ms": 1200, "output_price": 2, "success_rate": 1}
        profiles = [{**PROFILE, "tools": False}, {**PROFILE, "context": 64}, reliable, fast]
        self.assertEqual(rank(profiles, "Hello", True), [fast, reliable])
        self.assertEqual(rank(profiles, "Compare then verify", True), [reliable, fast])
        self.assertEqual(rank(profiles, "x" * 50000, False), [])


@unittest.skipUnless(apps.ready, "Use manage.py test to include endpoint tests")
class CatalogEndpointTests(TestCase):
    def test_auth_csrf_rate_and_no_storage(self):
        from django.contrib.auth.models import User

        from .models import Connection

        client = Client(enforce_csrf_checks=True)
        user = User.objects.create_user(username="operator")

        def post(**headers):
            return client.post(
                "/api/models",
                {"provider": "openai", "key": "test-only"},
                content_type="application/json",
                **headers,
            )

        with patch(
            "agent.providers.list_models", return_value={"models": [], "recommended": ""}
        ) as lookup:
            self.assertEqual(
                post(HTTP_X_CSRFTOKEN=client.get("/api/state").json()["csrf"]).status_code, 401
            )
            client.force_login(user)
            self.assertEqual(post().status_code, 403)
            from .models import Preferences

            Preferences.objects.create(owner=user)
            csrf = client.get("/api/state").json()["csrf"]
            for _ in range(8):
                self.assertEqual(post(HTTP_X_CSRFTOKEN=csrf).json(), {"models": [], "recommended": ""})
            self.assertEqual(post(HTTP_X_CSRFTOKEN=csrf).status_code, 429)
            self.assertEqual(lookup.call_count, 8)
        self.assertFalse(Connection.objects.filter(owner=user).exists())


@unittest.skipUnless(
    os.environ.get("RELAY_LIVE_PROVIDER") and os.environ.get("RELAY_LIVE_MODEL"),
    "Explicit opt-in required for potentially billable provider test",
)
class LiveProviderTest(unittest.IsolatedAsyncioTestCase):
    async def test_stream(self):
        profile = {
            **PROFILE,
            "provider": os.environ["RELAY_LIVE_PROVIDER"],
            "model": os.environ["RELAY_LIVE_MODEL"],
            "key": os.getenv("RELAY_LIVE_KEY", ""),
            "effort": "default",
        }
        messages = [{"role": "user", "content": "Reply only with the word OK."}]
        result = [event async for event in stream(profile, messages, [], 256)]
        self.assertTrue(any(event["type"] == "delta" and event["text"] for event in result))
