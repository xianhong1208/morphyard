"""Who a web request comes from, and so whose files and jobs it sees.

* **Sign-in on** (authentication on): the request carries the cookie of a session (`sign_in.py`) or an
  MCP Gate access token for this server (`Authorization: Bearer`). Either way the token is checked by
  the same verifier as `/mcp` (signature, issuer, audience, expiry, revocation feed,
  `required_scopes`). The owner is the token's `sub`, as for MCP calls, so a person's files and jobs
  are the same in both places.
* **Sign-in off** (authentication off, or `web.sign_in: off`): each browser gets a random id in an HttpOnly cookie and sees only what it
  made itself. (MCP calls without authentication all share one owner, `anonymous`; browsers do not.)

A browser sends its cookies on its own, so a request that changes something and is not made with a
bearer token must also carry `X-Morphyard-Web: 1`: another website cannot add that header without a
CORS preflight, which this server does not grant.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from fastapi import Request, Response
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser, BearerAuthBackend

from src.domain.exceptions import DomainException
from src.fastmcp_tools.operation_tool import current_owner

BROWSER_COOKIE = "morphyard_browser"
BROWSER_COOKIE_MAX_AGE = 30 * 24 * 3600
WEB_HEADER = "X-Morphyard-Web"

_BROWSER_ID = re.compile(r"[A-Za-z0-9_-]{43}")  # secrets.token_urlsafe(32)


@dataclass(frozen=True)
class Caller:
    owner: str
    user: AuthenticatedUser | None = None  # None while sign-in is off

    @contextmanager
    def active(self) -> Iterator[None]:
        """Make this caller's token the current one, as FastMCP does around a tool call: the tool
        policy reads the claims from there. A task started inside keeps it."""
        reset = auth_context_var.set(self.user)
        try:
            yield
        finally:
            auth_context_var.reset(reset)


async def web_caller(request: Request, response: Response) -> Caller:
    """The caller of a web request (a FastAPI dependency), or a refusal."""
    sign_in = request.app.state.web_sign_in
    if sign_in is None:
        return _browser(request, response)
    if "authorization" in request.headers:
        found = await BearerAuthBackend(sign_in.auth).authenticate(request)
        user = found[1] if found is not None else None
    else:
        check_web_header(request)
        session = await sign_in.current(request)
        user = AuthenticatedUser(session.access) if session is not None else None
    if user is None:
        raise DomainException("Sign in to use Morphyard.", "sign_in_required")
    caller = Caller(owner="", user=user)
    with caller.active():
        return Caller(owner=current_owner(), user=user)


def check_web_header(request: Request) -> None:
    if request.method not in ("GET", "HEAD") and request.headers.get(WEB_HEADER) != "1":
        raise DomainException(f"The request must carry the header {WEB_HEADER}: 1.",
                              "web_header_required")


def _browser(request: Request, response: Response) -> Caller:
    check_web_header(request)
    browser_id = request.cookies.get(BROWSER_COOKIE, "")
    if not _BROWSER_ID.fullmatch(browser_id):
        browser_id = secrets.token_urlsafe(32)
        response.set_cookie(BROWSER_COOKIE, browser_id, max_age=BROWSER_COOKIE_MAX_AGE,
                            path="/", httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
    # The owner names a folder on disk and appears in job records: never the cookie itself.
    return Caller(owner="browser:" + hashlib.sha256(browser_id.encode()).hexdigest())
