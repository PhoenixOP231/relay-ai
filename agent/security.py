import hashlib
import json
import logging
import re
import time
from datetime import timedelta
from typing import Literal

from django.conf import settings
from django.db.models import F
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from .models import Audit, Connection, Quota

logger = logging.getLogger("relay")


class PublicError(Exception):
    """Message safe to show to the signed-in user."""


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Credentials(Payload):
    username: str = Field(pattern=r"^[a-zA-Z0-9_@.+-]{1,80}$")
    password: str = Field(min_length=1, max_length=256)


class Config(Payload):
    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=60, pattern=r"^[\w .@()+-]+$")


class Server(Config):
    transport: Literal["builtin", "stdio", "http"]
    target: str = Field(default="", max_length=1024)
    token: str | None = Field(default=None, max_length=4096)
    timeout: int = Field(default=15, ge=1, le=60)
    retries: int = Field(default=1, ge=0, le=2)
    enabled: bool = True
    blocked: list[str] = Field(default_factory=list, max_length=256)


class Profile(Config):
    provider: Literal[
        "openai", "anthropic", "gemini", "openrouter", "ollama", "system_ollama", "compatible"
    ]
    model: str = Field(min_length=1, max_length=150)
    key: str | None = Field(default=None, max_length=4096)
    effort: Literal["default", "low", "medium", "high"] = "default"
    temperature: float | None = Field(default=None, ge=0, le=2)
    context: int = Field(default=8192, ge=1024, le=2000000)
    budget: int = Field(default=4096, ge=512, le=2000000)
    max_cost: float = Field(default=0, ge=0, le=10000)
    input_price: float = Field(default=0, ge=0, le=100000)
    output_price: float = Field(default=0, ge=0, le=100000)
    tools: bool = True
    fallback: int | None = Field(default=None, gt=0)


class PreferenceInput(Payload):
    memory: bool
    retention: int = Field(ge=1, le=3650)


class Note(Payload):
    id: int | None = Field(default=None, gt=0)
    text: str = Field(min_length=1, max_length=2000)


SENSITIVE = re.compile(
    r"(?i)(?:\b(?:sk-|gh[pousr]_|github_pat_|AKIA|AIza|xox[baprs]-)[\w-]{10,}|"
    r"-----BEGIN [\w ]*PRIVATE KEY-----[\s\S]*|"
    r"\b(?:bearer\s+|(?:api[_ -]?key|password|secret|token|authorization)[\"']?\s*[:=]\s*[\"']?)[^\s,;]+|"
    r"\w+://[^\s:/]+:[^\s@]+@)"
)


def clean(text: str, secrets: tuple[str, ...] = ()) -> str:
    for value in secrets:
        if value:
            text = text.replace(value, "[redacted]")
    return SENSITIVE.sub("[redacted]", text.replace("\x00", ""))


def unpack(row: Connection, private: bool = False) -> dict:
    field = "key" if row.kind == "profile" else "token"
    data = {**row.config, "id": row.pk}
    if private:
        data[field] = settings.VAULT.decrypt(row.encrypted.encode()).decode() if row.encrypted else ""
    else:
        data["has_" + field] = bool(row.encrypted)
        if row.kind == "profile":
            data["revision"] = row.updated.isoformat()
    return data


class KeySource(Payload):
    id: int = Field(gt=0)
    revision: str


def saved_key(user, source: dict) -> tuple[str, str]:
    ref = KeySource.model_validate(source)
    row = Connection.objects.get(owner=user, kind="profile", pk=ref.id)
    if not row.encrypted or row.updated.isoformat() != ref.revision:
        raise PublicError("Saved connection changed. Refresh and choose it again.")
    return row.config["provider"], unpack(row, True)["key"]


def save_config(user, kind: str, body: dict) -> None:
    from . import connectors, providers

    server = kind == "server"
    field = "token" if server else "key"
    if not server and "key_source" in body:
        provider, key = saved_key(user, body["key_source"])
        if body.get("id") is not None or "key" in body or body.get("provider") != provider:
            raise PublicError("Use a saved key only for a new model at the same provider.")
        body = {k: v for k, v in body.items() if k != "key_source"}
        body["key"] = key
    data = (Server if server else Profile).model_validate(body).model_dump()
    pk = data.pop("id")
    rows = Connection.objects.filter(owner=user, kind=kind)
    row = rows.get(pk=pk) if pk else Connection(owner=user, kind=kind)
    if not pk and rows.count() >= 16:
        raise PublicError("Remove an existing connection first. Limit is 16 per type.")
    data["name"] = data["name"].strip()
    if not data["name"] or rows.exclude(pk=pk).filter(config__name=data["name"]).exists():
        raise PublicError("Choose a unique connection name.")
    secret = data.pop(field)
    if secret is None and row.encrypted:
        if any(row.config.get(k) != data.get(k) for k in ("provider", "transport", "target")):
            raise PublicError("Enter a new credential when changing destinations.")
        secret = unpack(row, True)[field]
    if any(c in (secret or "") for c in "\r\n\x00"):
        raise PublicError("Invalid credential.")
    if server and data["transport"] == "stdio" and not user.is_staff:
        raise PublicError("Stdio presets require a staff account.")
    other = tuple(
        unpack(r, True)["key" if r.kind == "profile" else "token"]
        for r in Connection.objects.filter(owner=user).exclude(encrypted="")
    )
    public = json.dumps(data, ensure_ascii=False)
    if clean(public, (*other, secret or "")) != public:
        raise PublicError("Keep credentials out of public configuration fields.")
    if (
        not server
        and (fallback := data["fallback"])
        and (fallback == pk or not rows.filter(pk=fallback).exists())
    ):
        raise PublicError("Select another saved profile for fallback.")
    try:
        (connectors.validate_config if server else providers.validate_profile)(
            {**data, field: secret or "", "id": pk or 1}
        )
    except ValueError as exc:
        raise PublicError("Check connection details, credentials and operator permissions.") from exc
    row.encrypted = settings.VAULT.encrypt(secret.encode()).decode() if secret else ""
    row.config = data
    row.save()


def limit(identity: str, scope: str, maximum: int, seconds: int = 60) -> bool:
    slot = int(time.time()) // seconds
    bucket = hashlib.sha256(f"{identity}:{scope}:{slot}".encode()).hexdigest()
    row, created = Quota.objects.get_or_create(
        bucket=bucket, defaults={"expires": timezone.now() + timedelta(seconds=seconds)}
    )
    if created:
        return True
    return bool(Quota.objects.filter(pk=row.pk, count__lt=maximum).update(count=F("count") + 1))


def audit(user, event: str, **details):
    Audit.objects.create(owner=user, event=event, details=details)
    logger.info(json.dumps({"event": event, "user": user.pk, **details}))
