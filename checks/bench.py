"""Four authenticated clients, ten two-tool tasks per client."""

import asyncio
import json
import math
import secrets
import time
from contextlib import AsyncExitStack
from statistics import median

import httpx
import psutil
from workspace import instance


async def measure(origin, pid):
    proc = psutil.Process(pid)

    def memory():
        return sum(p.memory_info().rss for p in [proc, *proc.children(recursive=True)]) / 2**20

    results = []
    async with AsyncExitStack() as stack:
        clients = []
        for i in range(4):
            c = await stack.enter_async_context(
                httpx.AsyncClient(base_url=origin, trust_env=False, timeout=20)
            )
            c.headers["X-CSRFToken"] = (await c.get("/api/state")).json()["csrf"]
            (
                await c.post(
                    "/api/register", json={"username": f"load{i}", "password": secrets.token_urlsafe(24)}
                )
            ).raise_for_status()
            c.headers["X-CSRFToken"] = (await c.get("/api/state")).json()["csrf"]
            clients.append(c)

        async def batch(client):
            for i in range(10):
                start = time.perf_counter()
                first = None
                async with client.stream(
                    "POST", "/api/run", data={"text": f"Calculate {i}+32 and current time"}
                ) as response:
                    response.raise_for_status()
                    calls = []
                    answer = ""
                    async for line in response.aiter_lines():
                        event = json.loads(line)
                        if event["type"] == "delta":
                            first = first or time.perf_counter()
                            answer += event["text"]
                        if event.get("status") == "success":
                            calls.append(event["ms"])
                assert first and str(i + 32) in answer and len(calls) == 2 and event["type"] == "done", (
                    answer
                )
                results.append(
                    (
                        (time.perf_counter() - start) * 1000,
                        (first - start) * 1000,
                        median(calls),
                        memory(),
                    )
                )

        start = time.perf_counter()
        await asyncio.gather(*(batch(c) for c in clients))
        print("Runs", len(results), "runs/s", round(len(results) / (time.perf_counter() - start), 2))
        for name, series in zip(
            ["end-to-end ms", "first delta ms", "median tool ms", "sampled RSS MiB"],
            zip(*results, strict=True),
            strict=True,
        ):
            print(
                name,
                "p50",
                round(median(series), 2),
                "p95",
                round(sorted(series)[math.ceil(0.95 * len(series)) - 1], 2),
                "max",
                round(max(series), 2),
            )


if __name__ == "__main__":
    with instance() as server:
        asyncio.run(measure(*server))
