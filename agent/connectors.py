"""MCP trust boundary. Credentials and untrusted transport errors never leave this module."""

import asyncio
import ipaddress
import json
import os
import random
import re
import socket
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any
from urllib.parse import unquote

import httpx2
from jsonschema import Draft202012Validator, SchemaError
from mcp import Client, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from .builtin import server

_NAME = re.compile(r"[a-zA-Z0-9_.-]{1,96}")
_MAX_REPLY = 1_048_576
_MAX_ITEMS = 128
_SYNTHETIC = {"read_resource", "get_prompt"}


def _preset(target: str) -> list[str]:
    try:
        presets = json.loads(os.getenv("MCP_STDIO_PRESETS", "{}"))
        argv = presets[target]
        if isinstance(argv, list) and argv and all(isinstance(s, str) and s for s in argv):
            return argv
    except (KeyError, TypeError, ValueError):
        pass
    raise ValueError("Choose an operator-configured MCP stdio preset.")


def validate_config(config: dict) -> None:
    transport = config.get("transport")
    target, token = config.get("target", ""), config.get("token", "")
    if not isinstance(target, str) or not isinstance(token, str):
        raise ValueError("Invalid MCP connection parameters.")  # noqa: TRY004 - uniform validation contract
    if transport == "http":
        allowed = {s.strip() for s in os.getenv("MCP_HTTP_ENDPOINTS", "").split(",")}
        if target not in allowed or not re.fullmatch(
            r"https://[a-zA-Z0-9.:-]+(?:/[a-zA-Z0-9._~/-]*)?", target
        ):
            raise ValueError("Choose an operator-approved HTTPS MCP endpoint without URL credentials.")
        try:
            url = httpx2.URL(target)
            if not url.host or url.userinfo or str(url) != target:
                raise ValueError
        except (ValueError, httpx2.InvalidURL):
            raise ValueError("Use a canonical MCP endpoint URL.") from None
        if token and not re.fullmatch(r"[a-zA-Z0-9._~+/=-]{1,8192}", token):
            raise ValueError("Invalid MCP bearer credential.")
    elif token:
        raise ValueError("Only HTTPS MCP servers accept bearer credentials.")
    elif transport == "stdio" and _NAME.fullmatch(target):
        _preset(target)
    elif transport != "builtin" or target:
        raise ValueError("Invalid MCP transport or preset.")
    for key, lower, upper in (("timeout", 1, 120), ("retries", 0, 3)):
        value = config.get(key, lower)
        if type(value) is not int or not lower <= value <= upper:
            raise ValueError(f"Invalid MCP {key}.")
    blocked = config.get("blocked", [])
    if (
        not isinstance(blocked, list)
        or len(blocked) > 256
        or not all(isinstance(name, str) and _NAME.fullmatch(name) for name in blocked)
    ):
        raise ValueError("Invalid blocked tools.")


class _LimitedBody(httpx2.AsyncByteStream):
    def __init__(self, source: httpx2.AsyncByteStream):
        self.source = source

    async def __aiter__(self) -> AsyncIterator[bytes]:
        remaining = _MAX_REPLY
        async for chunk in self.source:
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError("MCP response exceeded the limit.")
            yield chunk

    async def aclose(self) -> None:
        await self.source.aclose()


class _PinnedTransport(httpx2.AsyncHTTPTransport):
    """Pin TCP to a validated address while preserving TLS SNI and the HTTP Host header."""

    def __init__(self, endpoint: str):
        super().__init__(trust_env=False)
        self.endpoint = httpx2.URL(endpoint)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url != self.endpoint:
            raise ValueError("Unexpected MCP endpoint.")
        host = request.url.host
        records = await asyncio.get_running_loop().getaddrinfo(
            host, request.url.port or 443, type=socket.SOCK_STREAM
        )
        addresses = [ipaddress.ip_address(record[4][0]) for record in records]
        if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
            raise ValueError("MCP endpoint must resolve only to public addresses.")
        request.extensions["sni_hostname"] = host
        request.url = request.url.copy_with(host=str(addresses[0]))
        response = await super().handle_async_request(request)
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            await response.aclose()
            raise ValueError("Compressed MCP responses are not accepted.")
        assert isinstance(response.stream, httpx2.AsyncByteStream)
        response.stream = _LimitedBody(response.stream)
        return response


@asynccontextmanager
async def _connect(config: dict) -> AsyncIterator[Client]:
    async with AsyncExitStack() as stack:
        endpoint: Any = server
        if config["transport"] == "http":
            target = config["target"]
            headers = {"Accept-Encoding": "identity"}
            if token := config.get("token"):
                headers["Authorization"] = f"Bearer {token}"
            http = await stack.enter_async_context(
                httpx2.AsyncClient(
                    transport=_PinnedTransport(target),
                    timeout=config.get("timeout", 15),
                    trust_env=False,
                    follow_redirects=False,
                    headers=headers,
                )
            )
            endpoint = streamable_http_client(target, http_client=http, max_sse_event_size=_MAX_REPLY)
        elif config["transport"] == "stdio":
            executable, *args = _preset(config["target"])
            errlog = stack.enter_context(open(os.devnull, "w"))  # noqa: ASYNC230, SIM115 - OS null device
            endpoint = stdio_client(StdioServerParameters(command=executable, args=args), errlog=errlog)
        # Validate a bounded schema subset ourselves. Never resolve remote schema references.
        async with Client(endpoint, validate_tool_results=False, cache=None) as client:
            yield client


async def _pages(client: Client, kind: str) -> list[Any]:
    if getattr(client.server_capabilities, kind) is None:
        return []
    items: list[Any] = []
    cursor = None
    for _ in range(8):
        page = await getattr(client, f"list_{kind}")(cursor=cursor)
        items.extend(getattr(page, kind))
        if len(items) > _MAX_ITEMS:
            raise ValueError("MCP catalogue too large.")
        cursor = page.next_cursor
        if not cursor:
            return items
    raise ValueError("MCP pagination limit exceeded.")


def _schema(schema: dict) -> dict:
    """Reject recursive, remote, regex and resource-intensive validation keywords."""
    if len(json.dumps(schema, allow_nan=False)) > 8192 or schema.get("type") != "object":
        raise ValueError("Unsupported MCP schema.")

    def clean(value: Any, depth: int = 0, field: str = "") -> Any:
        if depth > 14:
            raise ValueError("Nested MCP schema exceeds limits.")
        if isinstance(value, list):
            return [clean(v, depth + 1, field) for v in value]
        if isinstance(value, dict):
            if field in {"properties", "dependentSchemas", "dependentRequired"}:
                if not all(_NAME.fullmatch(key) for key in value):
                    raise ValueError("Unsupported MCP property name.")
                return {key: clean(item, depth + 1) for key, item in value.items()}
            if field in {"enum", "const"}:
                raise ValueError("Unsupported object-valued MCP constraint.")
            if value.keys() & {
                "$ref",
                "x-mcp-header",
                "$dynamicRef",
                "$recursiveRef",
                "$id",
                "pattern",
                "patternProperties",
                "uniqueItems",
                "contentSchema",
                "unevaluatedProperties",
                "unevaluatedItems",
            }:
                raise ValueError("Unsupported MCP schema keyword.")
            return {
                key: clean(item, depth + 1, key)
                for key, item in value.items()
                if (
                    key in Draft202012Validator.VALIDATORS
                    or key in {"then", "else", "minContains", "maxContains"}
                )
                and key != "format"
            }
        return value

    result = clean(schema)
    Draft202012Validator.check_schema(result)
    return result


def _text(value: str, token: str) -> str:
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", value)
    return value.replace(token, "[redacted]") if token else value


def _resource_uri_allowed(uri: str) -> bool:
    # A listed URI is exposed to the client and model. Avoid userinfo and signed URLs.
    return len(uri) <= 512 and "://" in uri and not re.search(r"[@?#\s\x00-\x1f]", unquote(uri))


def _wrapper(name: str, description: str, key: str, choices: list[str]) -> dict:
    properties: dict = {key: {"type": "string", "enum": choices}}
    if name == "get_prompt":
        properties["arguments"] = {"type": "object", "additionalProperties": {"type": "string"}}
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": [key],
            "additionalProperties": False,
        },
    }


async def _catalogue(client: Client, config: dict, outputs: dict) -> dict:
    tools, resources, prompts = await asyncio.gather(
        _pages(client, "tools"), _pages(client, "resources"), _pages(client, "prompts")
    )
    token = config.get("token", "")
    available = []
    names = set(_SYNTHETIC)
    for tool in tools:
        if not _NAME.fullmatch(tool.name) or tool.name in names:
            continue
        names.add(tool.name)
        try:
            schema = _schema(tool.input_schema)
            if tool.output_schema is not None:
                outputs[tool.name] = _schema(tool.output_schema)
        except (ValueError, RecursionError, SchemaError):
            continue
        # Never inject external free-form instructions or annotations into the model's tool definitions.
        description = (
            tool.description if config["transport"] == "builtin" else f"MCP operation {tool.name}"
        )
        available.append({"name": tool.name, "description": description or "", "inputSchema": schema})
    readable = [
        {"name": _text(resource.name, token)[:128], "uri": str(resource.uri)}
        for resource in resources
        if _resource_uri_allowed(str(resource.uri))
    ]
    templates = [
        {
            "name": p.name,
            "arguments": [{"name": a.name, "required": bool(a.required)} for a in p.arguments or []],
        }
        for p in prompts
        if _NAME.fullmatch(p.name) and all(_NAME.fullmatch(a.name) for a in p.arguments or [])
    ]
    if readable:
        available.append(
            _wrapper("read_resource", "Read a listed MCP resource.", "uri", [r["uri"] for r in readable])
        )
    if templates:
        available.append(
            _wrapper("get_prompt", "Retrieve a prompt as data.", "name", [p["name"] for p in templates])
        )
    result = {
        "protocol": client.protocol_version,
        "tools": [tool for tool in available if tool["name"] not in config.get("blocked", [])],
        "resources": readable,
        "prompts": templates,
    }
    serialized = json.dumps(result, ensure_ascii=False)
    if len(serialized) > 262_144 or (token and token in serialized):
        raise ValueError("MCP catalogue rejected.")
    return result


def _enabled(config: dict) -> None:
    validate_config(config)
    if not config.get("enabled", True):
        raise ValueError("MCP server is disabled.")


async def discover(config: dict) -> dict:
    """Open, negotiate and inspect a fresh connection. Only discovery may reconnect."""
    _enabled(config)
    retries = config.get("retries", 0)
    for attempt in range(retries + 1):
        try:
            async with asyncio.timeout(config.get("timeout", 15)), _connect(config) as client:
                return await _catalogue(client, config, {})
        except Exception:  # noqa: BLE001 - do not propagate untrusted transport errors
            if attempt == retries:
                break
            await asyncio.sleep(random.uniform(0.1, 0.3) * 2**attempt)
    raise ValueError(
        "MCP discovery failed. Check endpoint, credentials, timeout and server capabilities."
    )


async def _call(client: Client, name: str, arguments: dict, outputs: dict) -> str:
    parts: list[Any]
    if name == "read_resource":
        result = await client.session.read_resource(arguments["uri"])
        if not isinstance(result, types.ReadResourceResult):
            raise ValueError
        parts = result.contents
    elif name == "get_prompt":
        prompt = await client.session.get_prompt(arguments["name"], arguments.get("arguments"))
        if not isinstance(prompt, types.GetPromptResult):
            raise ValueError
        parts = [m.content for m in prompt.messages]
    else:
        # Use the session API to prohibit automatic resends after a schema change or input request.
        reply = await client.session.call_tool(name, arguments)
        if not isinstance(reply, types.CallToolResult) or reply.is_error:
            raise ValueError
        if name in outputs:
            Draft202012Validator(outputs[name]).validate(reply.structured_content)
        if reply.structured_content is not None:
            return json.dumps(reply.structured_content, ensure_ascii=False, allow_nan=False)
        parts = reply.content
    return "\n".join(
        p.text for p in parts if isinstance(p, (types.TextContent, types.TextResourceContents))
    )


async def invoke(config: dict, name: str, arguments: dict) -> str:
    """Re-discover before use. The caller must authorize external calls, including reads."""
    _enabled(config)
    if not _NAME.fullmatch(name) or name in config.get("blocked", []):
        raise ValueError("MCP operation is blocked.")
    if not isinstance(arguments, dict) or len(json.dumps(arguments, allow_nan=False)) > 131_072:
        raise ValueError("Invalid MCP arguments.")
    try:
        async with asyncio.timeout(config.get("timeout", 15)), _connect(config) as client:
            outputs: dict = {}
            catalogue = await _catalogue(client, config, outputs)
            tool = next(t for t in catalogue["tools"] if t["name"] == name)
            schema = tool["inputSchema"]
            if "properties" in schema and "additionalProperties" not in schema:
                schema = {**schema, "additionalProperties": False}
            Draft202012Validator(schema).validate(arguments)
            if name == "get_prompt":
                details = next(p for p in catalogue["prompts"] if p["name"] == arguments["name"])
                allowed = {a["name"]: a["required"] for a in details["arguments"]}
                provided = arguments.get("arguments", {})
                if provided.keys() - allowed.keys() or any(
                    r and k not in provided for k, r in allowed.items()
                ):
                    raise ValueError
            result = _text(await _call(client, name, arguments, outputs), config.get("token", ""))
            if not result.strip():
                raise ValueError
            if len(result) > 32768:
                return result[:32768] + "\n[truncated]"
            return result
    except Exception:  # noqa: BLE001 - transport errors may contain secrets
        raise ValueError("MCP call failed or returned no usable data. Outcome unconfirmed.") from None
