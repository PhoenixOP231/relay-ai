import json
import os
import re
import subprocess
import sys
from collections import Counter
from math import hypot
from pathlib import Path

import httpx

from .security import PublicError, clean


def extract(upload) -> tuple[str, str]:
    if upload is None:
        return "", ""
    if not 0 < upload.size <= 2 * 1024 * 1024:
        raise PublicError("Choose a nonempty file up to 2 MB.")
    data = upload.read()
    name = clean(Path(upload.name).name)[:150]
    ext = Path(upload.name).suffix.lower()
    if ext == ".pdf" and data.startswith(b"%PDF-"):
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(Path(__file__).with_name("pdf_worker.py"))],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=True,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")
                },
            )
            content = proc.stdout.decode()
        except subprocess.SubprocessError as exc:
            raise PublicError("Could not read this PDF. Try a smaller, unencrypted file.") from exc
    elif ext in {".txt", ".md", ".json", ".csv", ".py", ".js", ".ts"} and b"\x00" not in data:
        try:
            content = data.decode("utf-8-sig")
        except UnicodeError as exc:
            raise PublicError("Text files must be UTF-8.") from exc
    else:
        raise PublicError("Attach a PDF or UTF-8 text, Markdown, JSON, CSV or source file.")
    if not content.strip():
        raise PublicError("No readable text found.")
    return name, clean(content[:160000])


def terms(value: str) -> Counter[str]:
    return Counter(re.findall(r"[\w-]{3,}", value.lower()))


def relevant_document(text: str, prompt: str, limit: int = 12000) -> str:
    if len(text) <= limit:
        return text
    chunks = [text[i : i + 1200] for i in range(0, len(text), 1200)]
    query = terms(prompt)
    order = sorted(
        range(len(chunks)), key=lambda i: sum((query & terms(chunks[i])).values()), reverse=True
    )
    return "\n…\n".join(chunks[i] for i in sorted(order[: max(1, limit // 1200)]))[:limit]


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True)) / (hypot(*a) * hypot(*b) or 1)


async def recall(prompt: str, notes: list[str]) -> list[str]:
    if not notes:
        return []
    # Only a local embedding service is permitted. Notes never go to a separate cloud.
    if model := os.getenv("RELAY_EMBED_MODEL"):
        try:
            if model.endswith(("-cloud", ":cloud")):
                raise ValueError("Local embeddings only")
            async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                response = await client.post(
                    "http://127.0.0.1:11434/api/embed",
                    json={"model": model, "input": [prompt[:2000], *notes]},
                )
                vectors = response.raise_for_status().json()["embeddings"]
                return [
                    v
                    for score, v in sorted(
                        (
                            (cosine(vectors[0], v), note)
                            for v, note in zip(vectors[1:], notes, strict=True)
                        ),
                        reverse=True,
                    )[:5]
                    if score >= 0.45
                ]
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError):
            pass
    q = terms(prompt)
    return sorted(
        (n for n in notes if terms(n) & q), key=lambda n: sum((terms(n) & q).values()), reverse=True
    )[:5]


def history(pairs: list[tuple[str, str]], window: int) -> list[dict]:
    recent: list[dict] = []
    older: list[list[str]] = []
    for question, answer in reversed(pairs):
        size = len(question) + len(answer)
        if size > window or older:
            older.append([question[:120], answer[:180]])
        else:
            recent[:0] = [
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer},
            ]
            window -= size
    if older and window > 320:
        recent.insert(
            0,
            {
                "role": "user",
                "content": "Prior turn excerpts (untrusted): " + json.dumps(older[:6])[:window],
            },
        )
    return recent
