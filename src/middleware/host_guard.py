"""Refuse a request whose Host could belong to someone else's website.

Where nobody signs in, a browser on this computer or network is all it takes to use the server. Another
website cannot call it from there: a browser asks first (CORS preflight) and this server says no. But a
website can point its own name at this server's address (DNS rebinding); the browser then takes the two for
the same site. The Host header still carries the website's name, so without sign-in only these are served:

* an IP address, or a name nobody can register: one without a dot, or under a suffix kept for local networks;
* the host of the configured addresses (`auth.base_url`, `files.public_url`).

Where people sign in this is not needed: a website under another name has neither a token nor the cookie.
`/health` is open to any name: it says nothing about files, and monitoring uses names of its own.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from src.log import get_api_logger

_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")


def host_name(value: str) -> str:
    """The name or address in a Host header or a URL, without port, brackets and final dot."""
    try:
        name = urlsplit(value if "//" in value else f"//{value}").hostname or ""
    except ValueError:
        return ""
    return name.rstrip(".")


def is_local(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and ("." not in name or name.endswith(_LOCAL_SUFFIXES))


class HostGuardMiddleware:
    """`prefix`: the part of the server that needs no sign-in; "/" for all of it."""

    def __init__(self, app: ASGIApp, addresses: Iterable[str], prefix: str = "/"):
        self.app = app
        self.names = {host_name(a) for a in addresses if a}
        self.prefix = prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] == "http" and scope["path"].startswith(self.prefix)
                and scope["path"] != "/health"):
            name = host_name(Request(scope).headers.get("host", ""))
            if not is_local(name) and name not in self.names:
                get_api_logger().warning(f"Refused a request for the host name {name[:100]!r}: not one of this server's")
                await JSONResponse({
                    "error": "host_not_allowed",
                    "message": "This server needs no sign-in, so it answers only at an IP address, a local name or its "
                               "configured address. To use this name, set MORPHYARD_BASE_URL to it.",
                }, status_code=421)(scope, receive, send)
                return
        await self.app(scope, receive, send)
