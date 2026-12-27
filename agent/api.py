import hashlib
import json
import re
import time
import uuid
from datetime import timedelta
from pathlib import Path

from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, connection, transaction
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from pydantic import ValidationError as InputError

from . import connectors, providers
from .documents import extract
from .models import Chat, Connection, Memory, Preferences, Run
from .security import (
    Credentials,
    Note,
    PreferenceInput,
    PublicError,
    Server,
    audit,
    clean,
    limit,
    logger,
    save_config,
    unpack,
)


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def csrf_error(request, reason=""):
    return error("Session changed. Refresh this page.", 403)


def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"ok": True, "desktop": bool(settings.DESKTOP_DIR)})


def page(request, asset=""):
    path = settings.DIST / "assets" / asset if asset else settings.DIST / "index.html"
    if not path.is_file():
        return error("Run npm --prefix web run build first.", 404)
    types = {
        ".js": "text/javascript",
        ".css": "text/css",
        ".html": "text/html",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
        ".woff": "font/woff",
        ".png": "image/png",
        ".ico": "image/x-icon",
    }
    return HttpResponse(
        path.read_bytes(), content_type=types.get(Path(path).suffix, "application/octet-stream")
    )


def initialize(user):
    _, created = Preferences.objects.get_or_create(owner=user)
    if created:
        config = Server(name="Workspace", transport="builtin").model_dump(exclude={"token", "id"})
        Connection.objects.create(owner=user, kind="server", config=config)


def desktop_login(request):
    """Redeem a launch ticket once. Never assume ownership of an existing password account."""
    folder = settings.DESKTOP_DIR
    if not folder or request.META.get("REMOTE_ADDR") != "127.0.0.1":
        return error("Desktop sign-in is unavailable.", 403)
    data = json.loads(request.body)
    ticket = data.get("ticket") if isinstance(data, dict) else None
    if not isinstance(ticket, str) or not re.fullmatch("[0-9a-f]{64}", ticket):
        return error("Open the Relay shortcut again.", 403)
    marker = folder / (hashlib.sha256(ticket.encode()).hexdigest() + ".once")
    try:
        created = marker.stat().st_mtime
        marker.unlink()  # Atomic claim, including across simultaneous requests.
    except FileNotFoundError:
        return error("Launch link already used. Reopen Relay.", 403)
    if not 0 <= time.time() - created < 90:
        return error("Launch link expired. Reopen Relay.", 403)
    if not request.user.is_authenticated:
        identity = hashlib.sha256(str(folder.resolve()).encode()).hexdigest()[:32]
        with transaction.atomic():
            user, _ = User.objects.get_or_create(
                username="desktop:" + identity, defaults={"password": make_password(None)}
            )
            if not user.is_active or user.has_usable_password() or user.is_staff or user.is_superuser:
                return error("Desktop account unavailable.", 403)
            initialize(user)
        login(request, user)
        audit(user, "login.desktop")
    return JsonResponse({"ok": True})


def state(request):
    user = request.user
    result = {"csrf": get_token(request), "registration": settings.REGISTRATION, "user": None}
    if user.is_authenticated:
        prefs = Preferences.objects.get(owner=user)
        rows = list(Connection.objects.filter(owner=user))
        profiles = [unpack(r) for r in rows if r.kind == "profile"]
        result.update(
            user="Desktop" if user.username.startswith("desktop:") else user.username,
            desktop=bool(settings.DESKTOP_DIR),
            manage_local=settings.MANAGED_OLLAMA and user.username.startswith("desktop:"),
            preferences={"memory": prefs.memory, "retention": prefs.retention},
            memories=list(
                Memory.objects.filter(owner=user, expires__gt=timezone.now()).values(
                    "id", "text", "updated"
                )
            ),
            chats=list(Chat.objects.filter(owner=user).values("id", "title", "updated")),
            servers=[unpack(r) for r in rows if r.kind == "server"],
            profiles=profiles,
            quick_models=[fast for p in profiles if (fast := providers.flash_lite(p))],
        )
    else:
        result["first_visit"] = settings.REGISTRATION and not User.objects.exists()
    return JsonResponse(result)


def account(request, action, data):
    form = Credentials.model_validate(data)
    if action == "register":
        if not settings.REGISTRATION:
            return error("Registration is closed.", 403)
        user = User(username=form.username)
        if len(form.password) < 12:
            return error("Use at least 12 characters.")
        try:
            validate_password(form.password, user)
        except ValidationError as exc:
            return error(exc.messages[0])
        user.set_password(form.password)
        with transaction.atomic():
            user.save()
            initialize(user)
    else:
        logged_in = authenticate(request, username=form.username, password=form.password)
        if logged_in is None:
            return error("Incorrect username or password.", 401)
        user = logged_in
        initialize(user)
    login(request, user)
    audit(user, action)
    return JsonResponse({"ok": True})


def expire_stale(user):
    Run.objects.filter(
        owner=user, status="running", created__lt=timezone.now() - timedelta(seconds=200)
    ).update(
        status="interrupted",
        approval=None,
        answer="Run interrupted. Check external actions before retrying.",
    )


def conversation(user, pk):
    chat = Chat.objects.get(pk=pk, owner=user)
    expire_stale(user)
    messages = []
    for run in chat.runs.filter(owner=user):
        messages.extend(
            [
                {"role": "user", "text": run.question, "file": run.filename, "events": []},
                {
                    "role": "assistant",
                    "text": run.answer
                    or ("Run in progress." if run.status == "running" else run.status),
                    "events": run.events,
                    "status": run.status,
                    "run": str(run.id),
                },
            ]
        )
    return JsonResponse({"messages": messages})


def begin(request):
    from .engine import events

    user = request.user
    data = request.POST
    text = data.get("text", "").strip()
    if not 1 <= len(text) <= 16000:
        return error("Enter 1 to 16,000 characters.")
    profile = data.get("profile", "local")
    if profile != "local" and data.get("share") != "yes":
        return error("Confirm sharing with the selected model.", 403)
    effort = data.get("effort", "default")
    if effort not in ("default", "low", "medium", "high"):
        return error("Invalid reasoning effort.")
    rows = list(Connection.objects.filter(owner=user))
    if profile not in {"auto", "local"} and not any(
        r.kind == "profile"
        and str(r.pk) == profile.removeprefix("flash-lite:")
        and data.get("revision") == r.updated.isoformat()
        and (not profile.startswith("flash-lite:") or providers.flash_lite(unpack(r)))
        for r in rows
    ):
        return error("Model settings changed. Refresh and confirm the destination again.", 409)
    secret_values = tuple(
        unpack(r, True)["key" if r.kind == "profile" else "token"] for r in rows if r.encrypted
    )
    text = clean(text, secret_values)
    filename, document = extract(request.FILES.get("file"))
    document = clean(document, secret_values)
    filename = clean(filename, secret_values)
    pk = data.get("chat")
    fingerprint = hashlib.sha256(json.dumps([text, document, profile]).encode()).hexdigest()
    expire_stale(user)
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        if Run.objects.filter(
            owner=user, fingerprint=fingerprint, created__gt=timezone.now() - timedelta(seconds=5)
        ).exists():
            return error("Duplicate request. Wait a few seconds before trying again.", 409)
        stored = "Direct MCP call" if text.startswith("/call ") else text
        chat = (
            Chat.objects.get(pk=pk, owner=user)
            if pk
            else Chat.objects.create(owner=user, title=stored[:90])
        )
        run = Run.objects.create(
            owner=user, chat=chat, question=stored, filename=filename, fingerprint=fingerprint
        )
        run.question = text
        chat.save(update_fields=["updated"])
        audit(user, "run.start", run=str(run.id))
    response = StreamingHttpResponse(
        events(run, profile, effort, document, secret_values, rows, data.get("tools") != "off"),
        content_type="application/x-ndjson",
    )
    response["X-Accel-Buffering"] = "no"
    return response


def mutate(user, action, data):
    if action in ("profile", "server"):
        save_config(user, action, data)
    elif action == "preferences":
        options = PreferenceInput.model_validate(data)
        prefs = Preferences.objects.select_for_update().get(owner=user)
        if options.retention != prefs.retention:
            from django.db.models import F

            Memory.objects.filter(owner=user, expires__gt=timezone.now()).update(
                expires=F("updated") + timedelta(days=options.retention)
            )
        Preferences.objects.filter(owner=user).update(**options.model_dump())
    elif action == "memory":
        note = Note.model_validate(data)
        prefs = Preferences.objects.get(owner=user)
        values = tuple(
            unpack(r, True)["key" if r.kind == "profile" else "token"]
            for r in Connection.objects.filter(owner=user).exclude(encrypted="")
        )
        if clean(note.text, values) != note.text or not note.text.strip():
            raise PublicError("Save a preference without credentials or private tokens.")
        notes = Memory.objects.filter(owner=user, expires__gt=timezone.now())
        if not note.id and notes.count() >= 100:
            raise PublicError("Remove a saved memory first. Maximum 100.")
        entry = notes.get(pk=note.id) if note.id else Memory(owner=user)
        entry.text = note.text.strip()
        entry.expires = timezone.now() + timedelta(days=prefs.retention)
        entry.save()
    elif action == "delete":
        record: Chat | Memory | Connection
        kind = data["kind"]
        pk = int(data["id"])
        if kind == "chat":
            record = Chat.objects.get(pk=pk, owner=user)
            expire_stale(user)
            if record.runs.filter(status="running").exists():
                raise PublicError("Stop the active run first.")
        elif kind == "memory":
            record = Memory.objects.get(pk=pk, owner=user)
        elif kind in ("profile", "server"):
            record = Connection.objects.get(pk=pk, owner=user, kind=kind)
            if kind == "profile":
                for row in Connection.objects.filter(owner=user, kind="profile", config__fallback=pk):
                    row.config["fallback"] = None
                    row.save()
        else:
            raise PublicError("Invalid record type.")
        record.delete()
    elif action in ("approve", "stop"):
        runs = Run.objects.filter(pk=uuid.UUID(str(data["run"])), owner=user, status="running")
        if action == "approve":
            if type(data.get("allow")) is not bool or not runs.filter(
                approval=uuid.UUID(str(data["id"])), allowed=None
            ).update(allowed=data["allow"]):
                raise PublicError("Approval unavailable or already decided.")
        elif not runs.update(status="cancelled", approval=None):
            raise PublicError("Run already ended.")
    else:
        raise PublicError("Unknown operation.")
    details: dict = {}
    if action in ("approve", "stop"):
        details["run"] = str(uuid.UUID(str(data["run"])))
        if action == "approve":
            details.update(allow=data["allow"], id=str(uuid.UUID(str(data["id"]))))
    audit(user, action, **details)


def api(request, action, pk=None):
    try:
        if request.method != ("GET" if action in ("state", "chat") else "POST"):
            return error("Method not allowed.", 405)
        user = request.user
        identity = str(user.pk) if user.is_authenticated else request.META.get("REMOTE_ADDR", "")
        if action == "import-gguf":
            if (
                not settings.MANAGED_OLLAMA
                or not user.is_authenticated
                or not user.username.startswith("desktop:")
            ):
                return error("Use the Desktop workspace to import models.", 403)
            from .local_models import import_chunk

            try:
                return JsonResponse(import_chunk(request))
            except ValueError as exc:
                return error(str(exc))
            except OSError:
                return error("Could not store the model. Check free disk space and retry.", 507)
        scope = "auth" if action in ("login", "register", "desktop") else "general"
        if not limit(identity, scope, 12 if scope == "auth" else 180):
            return error("Too many requests. Retry in a minute.", 429)
        if action == "state":
            return state(request)
        if action == "desktop":
            return desktop_login(request)
        if action in ("login", "register"):
            return account(request, action, json.loads(request.body))
        if not user.is_authenticated:
            return error("Sign in to continue.", 401)
        if action == "logout":
            Run.objects.filter(owner=user, status="running").update(status="cancelled", approval=None)
            logout(request)
        elif action == "chat":
            return conversation(user, pk)
        elif action == "run":
            if not limit(identity, "runs", 20):
                return error("Run limit reached. Retry in a minute.", 429)
            return begin(request)
        else:
            data = json.loads(request.body)
            if not isinstance(data, dict):
                return error("Expected a JSON object.")
            if action == "pull":
                if not settings.MANAGED_OLLAMA or not user.username.startswith("desktop:"):
                    return error("Use the installed Desktop workspace to download models.", 403)
                if set(data) != {"model"} or not providers.valid_local_name(data["model"]):
                    return error("Use a local Ollama name like llama3.2:3b or publisher/model:tag.")
                if not limit(identity, "pull", 4):
                    return error("Too many download attempts. Retry in a minute.", 429)
                return StreamingHttpResponse(
                    providers.pull_local(data["model"]), content_type="application/x-ndjson"
                )
            if action == "models":
                if not limit(identity, "models", 8):
                    return error("Model lookup limit reached. Retry in a minute.", 429)
                if data.keys() - {"provider", "key"}:
                    return error("Supply only a provider and optional key.")
                try:
                    return JsonResponse(
                        async_to_sync(providers.list_models)(data["provider"], data.get("key", ""))
                    )
                except providers.CatalogError as exc:
                    return error(str(exc), exc.status)
                except ValueError:
                    return error("Check the selected provider, key and discovery settings.")
            if action == "discover":
                config = unpack(
                    Connection.objects.get(pk=int(data["id"]), owner=user, kind="server"), True
                )
                if config["transport"] == "stdio" and not user.is_staff:
                    return error("Stdio presets require a staff account.", 403)
                try:
                    result = async_to_sync(connectors.discover)(
                        {**config, "blocked": [], "enabled": True}
                    )
                    return JsonResponse(result)
                except (TimeoutError, ValueError):
                    return error(
                        "Discovery failed. Check server permissions and connection settings.", 502
                    )
            with transaction.atomic():
                mutate(user, action, data)
        return JsonResponse({"ok": True})
    except PublicError as exc:
        return error(str(exc))
    except ObjectDoesNotExist:
        return error("Record not found.", 404)
    except IntegrityError:
        return error("A run is active or this record already exists.", 409)
    except InputError as exc:
        field = exc.errors(include_input=False)[0]["loc"]
        return error("Invalid value for " + str(field[0] if field else "request")[:60] + ".")
    except (ValueError, KeyError, TypeError, OverflowError, ValidationError, RecursionError):
        return error("Invalid request.")
    except Exception as exc:  # noqa: BLE001 - redact boundary failures
        logger.error(json.dumps({"event": "api.error", "error": type(exc).__name__}))
        return error("Request failed. Check service configuration.", 500)
