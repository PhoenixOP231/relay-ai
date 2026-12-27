"""Desktop-only transfers. Bytes come from a file picker, never a client-provided path."""

import hashlib
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

import httpx
from django.conf import settings

_start_lock = threading.Lock()
_upload_lock = threading.Lock()


def ensure_runtime():
    if not settings.configured or not settings.MANAGED_OLLAMA:
        return

    try:
        with _start_lock:
            _start_server()
    except (OSError, RuntimeError, httpx.HTTPError):
        raise ValueError("Local Ollama did not start. Close Relay and open it again.") from None


def _start_server():
    with httpx.Client(
        base_url=ollama_origin(), trust_env=False, timeout=httpx.Timeout(10, connect=0.4)
    ) as client:
        for attempt in range(45):
            try:
                client.get("/api/version").raise_for_status()
                break
            except httpx.TransportError:
                if not attempt:
                    with (settings.LOCAL / "ollama.log").open("ab") as log:
                        subprocess.Popen(
                            [str(settings.LOCAL / "ollama/ollama.exe"), "serve"],
                            env={
                                **os.environ,
                                "OLLAMA_HOST": ollama_origin().removeprefix("http://"),
                                "OLLAMA_NO_CLOUD": "1",
                                "OLLAMA_MODELS": str(settings.LOCAL / "models"),
                                "OLLAMA_CONTEXT_LENGTH": "8192",
                            },
                            stdin=subprocess.DEVNULL,
                            stdout=log,
                            stderr=log,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                time.sleep(0.25)
        else:
            raise RuntimeError("Ollama did not start. See .local/ollama.log")


def ollama_origin():
    base = os.getenv("RELAY_OLLAMA_URL", "http://127.0.0.1:11435/v1")
    if base not in {"http://127.0.0.1:11434/v1", "http://127.0.0.1:11435/v1"}:
        raise ValueError("Use the desktop Ollama service.")
    return base.removesuffix("/v1")


def _register(path, label):
    ensure_runtime()
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(0)
        # A short digest keeps separate downloads with similar names distinct.
        name = f"{label}-{digest[:12]}:latest"
        blob = "sha256:" + digest
        try:
            with httpx.Client(base_url=ollama_origin(), timeout=600, trust_env=False) as client:
                if not client.head("/api/blobs/" + blob).is_success:
                    client.post("/api/blobs/" + blob, content=source).raise_for_status()
                result = (
                    client.post(
                        "/api/create",
                        json={
                            "model": name,
                            "files": {"model.gguf": blob},
                            "stream": False,
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                if result.get("status") != "success":
                    raise ValueError
                info = client.post("/api/show", json={"model": name}).raise_for_status().json()
        except (ValueError, AttributeError, httpx.HTTPError):
            raise ValueError(
                "Ollama couldn't import this file. Use a complete, supported GGUF chat model and check disk space."
            ) from None
    capabilities = info.get("capabilities", [])
    if "completion" not in capabilities or info.get("remote_model") or info.get("remote_host"):
        raise ValueError("Choose a local GGUF chat model with text generation support.")
    return {"model": name, "tools": "tools" in capabilities}


def import_chunk(request):
    """One sequential transfer per Desktop workspace. Keep the ordinary 2 MB request limit."""
    root = settings.LOCAL / "imports"
    root.mkdir(mode=0o700, exist_ok=True)
    token = request.headers.get("X-Upload", "")
    if token and not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("Invalid upload.")
    owner = str(request.user.pk)
    path = root / f"{owner}-{token}.part"
    with _upload_lock:
        if request.headers.get("X-Cancel") == "1" and token:
            path.unlink(missing_ok=True)
            return {"cancelled": True}
        offset = request.headers.get("X-Offset", "")
        total = request.headers.get("X-Size", "")
        if not all(re.fullmatch("[0-9]{1,15}", n) for n in [offset, total]):
            raise ValueError("Invalid file size.")
        start, size = int(offset), int(total)
        chunk = request.body
        end = start + len(chunk)
        if not chunk or end > size or (end < size and len(chunk) != 2_000_000):
            raise ValueError("Incomplete file transfer.")
        if not token:
            if start or not chunk.startswith(b"GGUF") or size < 24:
                raise ValueError("Choose a complete .gguf model file.")
            for stale in root.glob(f"{owner}-*.part"):
                if time.time() - stale.stat().st_mtime > 3600:
                    stale.unlink(missing_ok=True)
                else:
                    raise ValueError("Another import is active. Cancel it or restart Relay.")
            if shutil.disk_usage(root).free < size * 2:
                raise ValueError("Free twice the file size for the temporary copy and model.")
            token = secrets.token_hex(16)
            path = root / f"{owner}-{token}.part"
        elif not path.is_file() or path.stat().st_size != start:
            raise ValueError("File transfer interrupted. Select the file again.")
        try:
            with path.open("ab" if start else "xb") as output:
                output.write(chunk)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        if end < size:
            return {"upload": token}
        label = request.headers.get("X-Model", "")
        if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", label):
            label = "local"
        final = path.with_suffix(".gguf")
        path.rename(final)
    try:
        return _register(final, label)
    finally:
        final.unlink(missing_ok=True)
