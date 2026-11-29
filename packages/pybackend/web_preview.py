"""Opt-in, origin-isolated previews of explicitly permitted loopback HTTP ports."""

import asyncio
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import PlainTextResponse, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from config import get_backend_port

# Never forward gateway credentials, cookies, or arbitrary forwarded headers.
REQUEST_HEADERS = {
    "accept",
    "accept-encoding",
    "accept-language",
    "cache-control",
    "content-type",
    "content-length",
    "if-modified-since",
    "if-none-match",
    "range",
    "user-agent",
}
HOP_HEADERS = {
    b"connection",
    b"keep-alive",
    b"proxy-authenticate",
    b"proxy-authorization",
    b"te",
    b"trailer",
    b"transfer-encoding",
    b"upgrade",
    b"set-cookie",
}


def _domain() -> str:
    domain = os.environ.get("MADE_PREVIEW_DOMAIN", "").lower().strip()
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain):
        return ""
    return domain


def _permitted(port: int) -> bool:
    reserved = {get_backend_port(), 3000, 5173}
    return (
        1 <= port <= 65535
        and port not in reserved
        and str(port)
        in {
            item.strip()
            for item in os.environ.get("MADE_PREVIEW_PORTS", "").split(",")
        }
    )


async def preview_url(port: int) -> str:
    if not 1 <= port <= 65535:
        raise HTTPException(400, "Enter a port between 1 and 65535.")
    domain = _domain()
    if not domain:
        raise HTTPException(503, "Local previews are not configured on this host.")
    if not _permitted(port):
        raise HTTPException(403, "This port is not permitted for previews.")
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", port), timeout=3
        )
        writer.close()
    except (OSError, TimeoutError) as exc:
        raise HTTPException(502, f"No server is reachable on port {port}.") from exc
    return f"https://{port}.{domain}/"


def _preview_host(scope: Scope) -> str:
    # The gateway must preserve the original Host and reject unknown hosts.
    return Headers(scope=scope).get("host", "").split(":", 1)[0].lower().rstrip(".")


def _response_headers(
    upstream: httpx.Response, port: int
) -> list[tuple[bytes, bytes]]:
    blocked = HOP_HEADERS | {
        item.strip().lower().encode()
        for item in upstream.headers.get("connection", "").split(",")
    }
    result = []
    for key, value in upstream.headers.raw:
        key = key.lower()
        if key in blocked:
            continue
        if key == b"location":
            location = urlsplit(value.decode("latin-1"))
            try:
                local = (
                    location.hostname in {"localhost", "127.0.0.1"}
                    and (location.port or 80) == port
                    and location.scheme in {"", "http"}
                )
            except ValueError:
                local = False
            if local:
                path = location.path or "/"
                # A double slash is interpreted by browsers as another authority.
                path = "/" + path.lstrip("/")
                if location.query:
                    path += "?" + location.query
                if location.fragment:
                    path += "#" + location.fragment
                value = path.encode("latin-1")
        result.append((key, value))
    return result


async def _proxy(scope: Scope, receive: Receive, send: Send, port: int) -> None:
    request = Request(scope, receive)
    raw_path = scope.get("raw_path") or request.url.path.encode()
    if scope["query_string"]:
        raw_path += b"?" + scope["query_string"]
    url = httpx.URL(
        scheme="http", host="127.0.0.1", port=port, raw_path=raw_path
    )
    headers = [
        (key, value)
        for key, value in request.headers.items()
        if key.lower() in REQUEST_HEADERS
    ]
    content = (
        request.stream()
        if "content-length" in request.headers
        or "transfer-encoding" in request.headers
        else None
    )
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=30
    ) as client:
        try:
            upstream = await client.send(
                client.build_request(
                    request.method, url, headers=headers, content=content
                ),
                stream=True,
            )
        except httpx.HTTPError:
            await PlainTextResponse(
                f"Cannot reach localhost:{port}. Start the server and refresh.",
                status_code=502,
            )(scope, receive, send)
            return
        try:
            response = StreamingResponse(
                upstream.aiter_raw(), status_code=upstream.status_code
            )
            response.raw_headers = _response_headers(upstream, port)
            await response(scope, receive, send)
        finally:
            await upstream.aclose()


class PreviewMiddleware:
    """Preview hosts never fall through to the privileged MADE routes."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        domain = _domain()
        host = _preview_host(scope)
        if not domain or not (host == domain or host.endswith("." + domain)):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            # Never expose MADE's terminal WebSocket on a preview host.
            # WebSocket forwarding is not part of this initial HTTP implementation.
            await send({"type": "websocket.close", "code": 1008})
            return
        prefix = host.removesuffix("." + domain)
        if not re.fullmatch(r"[1-9][0-9]{0,4}", prefix) or not _permitted(
            int(prefix)
        ):
            await PlainTextResponse("Preview port not permitted.", status_code=403)(
                scope, receive, send
            )
            return
        await _proxy(scope, receive, send, int(prefix))
