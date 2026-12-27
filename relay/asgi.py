import os

from asgiref.typing import ASGIReceiveCallable, ASGISendCallable, ASGISendEvent, Scope
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "relay.settings")
django_app = get_asgi_application()
CSP = (
    b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    b"img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; "
    b"base-uri 'none'; form-action 'self'"
)


async def application(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:
    async def secure(event: ASGISendEvent) -> None:
        if event["type"] == "http.response.start":
            headers = list(event.get("headers", []))
            headers += [
                (b"content-security-policy", CSP),
                (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                (
                    b"cache-control",
                    b"public,max-age=31536000,immutable"
                    if str(scope.get("path", "")).startswith("/assets/")
                    else b"no-store",
                ),
            ]
            event["headers"] = headers
        await send(event)

    if scope["type"] != "http":
        raise ValueError("HTTP only")
    # Limit the actual bytes, including chunked requests, before Django spools files.
    if scope["type"] == "http":
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            body.extend(message.get("body", b""))
            if len(body) > 2_200_000:
                await secure(
                    {
                        "type": "http.response.start",
                        "status": 413,
                        "trailers": False,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send(
                    {
                        "type": "http.response.body",
                        "more_body": False,
                        "body": b'{"error":"Upload exceeds 2 MB."}',
                    }
                )
                return
            if not message.get("more_body"):
                break
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            data, sent = bytes(body), True
            return {"type": "http.request", "body": data}

        await django_app(scope, replay, secure)
