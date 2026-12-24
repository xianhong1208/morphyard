"""Signing in to the web app with MCP Gate, and the sessions that follow.

A session is a random id in an HttpOnly cookie; the tokens stay in this process's memory, so they are
never in the browser nor on disk, and a restart signs everybody out. There are two ways in:

* **MCP Gate's sign-in page** (`gate_client.py`). MCP Gate sends people back only to an https address or
  to this computer, so it is offered when `files.public_url` (or `auth.base_url`) is one of those and
  the browser can reach it. The access token lives minutes and is renewed with the refresh token.
* **A pasted token** (a personal access token for this server), for everything else, such as plain
  http on a LAN. The session ends when the token does.

Either way every request checks the session's access token with the verifier `/mcp` uses, so a token
revoked in MCP Gate stops working here at the same moment.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request, Response
from fastmcp.server.auth import AccessToken

from src.api.web.gate_client import GateClient, GrantRefused, Tokens
from src.auth import resolve_auth_settings
from src.domain.exceptions import DomainException
from src.domain.files import is_loopback_url, resolve_public_url
from src.log import get_logger

logger = get_logger("auth")

SESSION_COOKIE = "morphyard_session"
ATTEMPT_COOKIE = "morphyard_sign_in"
SESSION_MAX_SEC = 12 * 3600
ATTEMPT_MAX_SEC = 600
MAX_ATTEMPTS = 1000      # sign-ins under way at once; anyone can start one, so the oldest give way
RENEW_BEFORE_SEC = 60
CALLBACK_PATH = "/api/web/sign-in/callback"


@dataclass
class Session:
    tokens: Tokens
    access: AccessToken
    ends_at: float
    renewing: asyncio.Task | None = None


@dataclass(frozen=True)
class Attempt:
    """A sign-in on its way through MCP Gate."""
    verifier: str
    next_path: str
    started_at: float = field(default_factory=time.time)


def _key(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def safe_next(path: str | None) -> str:
    """A path of this site to go to after signing in; anything else becomes `/`."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path \
            or any(ord(ch) < 33 or ord(ch) == 127 for ch in path):
        return "/"
    return path


class SignIn:
    def __init__(self, auth: Any, gate: GateClient, public_url: str):
        self.auth = auth
        self.gate = gate
        self.public_url = public_url.rstrip("/")
        self._sessions: dict[str, Session] = {}
        self._attempts: OrderedDict[str, Attempt] = OrderedDict()

    # ------------------------------------------------------------ cookies

    def _secure(self, request: Request) -> bool:
        public = urlsplit(self.public_url)
        return request.url.scheme == "https" or (
            public.scheme == "https" and request.headers.get("host") == public.netloc)

    def _cookie(self, name: str, request: Request) -> str:
        # A __Host- cookie cannot be set by another host of the same domain, nor over plain http.
        return f"__Host-{name}" if self._secure(request) else name

    def _set(self, response: Response, request: Request, name: str, value: str, max_age: int,
             samesite: str) -> None:
        response.set_cookie(self._cookie(name, request), value, max_age=max_age, path="/", httponly=True,
                            samesite=samesite, secure=self._secure(request))

    def _clear(self, response: Response, request: Request, name: str) -> None:
        response.delete_cookie(self._cookie(name, request), path="/", httponly=True,
                               secure=self._secure(request))

    # ------------------------------------------------------------ through MCP Gate

    def redirect_offered(self, request: Request) -> bool:
        """Whether this browser can sign in on MCP Gate's page and come back."""
        if urlsplit(self.public_url).scheme == "https":
            return True
        return is_loopback_url(self.public_url) and is_loopback_url(f"//{request.headers.get('host', '')}")

    def wrong_host(self, request: Request) -> bool:
        """The sign-in has to start on the address MCP Gate sends people back to: its cookie is only
        sent there (localhost and 127.0.0.1 are two addresses)."""
        return request.headers.get("host") != urlsplit(self.public_url).netloc

    async def begin(self, request: Request, response: Response, next_path: str) -> str:
        """Start a sign-in; returns MCP Gate's address for it."""
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        url = await self.gate.authorize_url(state=state, challenge=challenge)
        self._attempts[_key(state)] = Attempt(verifier, next_path)
        while len(self._attempts) > MAX_ATTEMPTS:
            self._attempts.popitem(last=False)
        # Lax: MCP Gate's redirect back comes from another site, and Strict would keep the cookie home.
        self._set(response, request, ATTEMPT_COOKIE, state, ATTEMPT_MAX_SEC, "lax")
        return url

    def take_attempt(self, request: Request, response: Response, state: str) -> Attempt | None:
        """The sign-in this browser started with this state, once."""
        cookie = request.cookies.get(self._cookie(ATTEMPT_COOKIE, request), "")
        self._clear(response, request, ATTEMPT_COOKIE)
        if not state or not secrets.compare_digest(cookie.encode(), state.encode()):
            return None
        attempt = self._attempts.pop(_key(state), None)
        if attempt is None or time.time() - attempt.started_at > ATTEMPT_MAX_SEC:
            return None
        return attempt

    async def finish(self, request: Request, response: Response, attempt: Attempt, code: str) -> None:
        tokens = await self.gate.redeem(code, attempt.verifier)
        await self._open(request, response, tokens)

    # ------------------------------------------------------------ sessions

    async def paste(self, request: Request, response: Response, token: str) -> Session:
        return await self._open(request, response, Tokens(access=token, refresh=None))

    async def _open(self, request: Request, response: Response, tokens: Tokens) -> Session:
        access = await self.auth.verify_token(tokens.access)
        if access is None:
            raise DomainException("This token is not valid for this server: it may have expired, been "
                                  "revoked, or been issued for another service.", "invalid_token")
        now = time.time()
        self._sessions = {k: s for k, s in self._sessions.items() if s.ends_at > now}
        ends_at = now + SESSION_MAX_SEC
        if tokens.refresh is None and access.expires_at:
            ends_at = min(ends_at, access.expires_at)
        await self._drop(request)  # signing in again: the browser forgets the old session, so end it
        session = Session(tokens=tokens, access=access, ends_at=ends_at)
        session_id = secrets.token_urlsafe(32)
        self._sessions[_key(session_id)] = session
        self._set(response, request, SESSION_COOKIE, session_id, max(1, int(ends_at - now)), "strict")
        logger.info(f"[web sign-in] signed in ({'MCP Gate' if tokens.refresh else 'pasted token'}), "
                    f"client {access.client_id}")
        return session

    def _find(self, request: Request) -> tuple[str, Session] | None:
        key = _key(request.cookies.get(self._cookie(SESSION_COOKIE, request), ""))
        session = self._sessions.get(key)
        if session is None:
            return None
        if session.ends_at <= time.time():
            del self._sessions[key]
            return None
        return key, session

    async def current(self, request: Request) -> Session | None:
        """The browser's session with a checked access token; None when it has to sign in."""
        found = self._find(request)
        if found is None:
            return None
        key, session = found
        if session.tokens.refresh and (session.access.expires_at or 0) - time.time() < RENEW_BEFORE_SEC:
            # One renewal at a time, and one that a closed tab cannot interrupt: MCP Gate takes each
            # refresh token once and treats a second use as theft.
            if session.renewing is None:
                session.renewing = asyncio.create_task(self._renew(key, session))
            await asyncio.shield(session.renewing)
            if key not in self._sessions:  # MCP Gate refused: the grant is gone
                return None
        access = await self.auth.verify_token(session.tokens.access)
        if access is None:
            return None
        session.access = access
        return session

    async def _renew(self, key: str, session: Session) -> None:
        try:
            tokens = await self.gate.refresh(session.tokens.refresh)
            access = await self.auth.verify_token(tokens.access)
            session.tokens = Tokens(access=tokens.access, refresh=tokens.refresh or session.tokens.refresh)
            if access is not None:
                session.access = access
        except GrantRefused:
            self._sessions.pop(key, None)
        except DomainException:
            pass  # MCP Gate is away: the access token is used for as long as it is valid
        finally:
            session.renewing = None

    async def end(self, request: Request, response: Response) -> None:
        """Sign out: here at once, and in MCP Gate for a sign-in made through it. A pasted token is
        the person's own and stays valid."""
        self._clear(response, request, SESSION_COOKIE)
        await self._drop(request)

    async def _drop(self, request: Request) -> None:
        found = self._find(request)
        if found is None:
            return
        key, session = found
        del self._sessions[key]
        if session.renewing is not None:
            await asyncio.shield(session.renewing)
        if session.tokens.refresh:
            try:
                await self.gate.revoke(session.tokens.refresh)
            except DomainException:
                logger.warning("[web sign-in] the session ended here, but MCP Gate did not revoke its token")

    async def aclose(self) -> None:
        await self.gate.aclose()


def init_sign_in(config, auth) -> SignIn | None:
    """The web app's sign-in for `config`, or None when it has none; says once which it is."""
    settings = resolve_auth_settings(config)
    if settings is None and auth is not None:
        logger.warning("Web app: on at /api/web, without sign-in: MORPHYARD_MCP_KEY protects /mcp only, so anyone who "
                       "can reach this server can convert files in the web app. MORPHYARD_WEB_ENABLED=false turns it off")
        return None
    if settings is None:
        logger.info("Web app: on at /api/web, without sign-in (authentication is off)")
        return None
    if config.web.sign_in == "off":
        logger.warning("Web app: sign-in is OFF (MORPHYARD_WEB_SIGN_IN=off) while /mcp asks for tokens: anyone "
                       "who can reach this server can convert files in the web app, and MCP Gate's per-person "
                       "rules and quotas do not apply to them")
        return None
    public_url = resolve_public_url(config)
    gate = GateClient(issuer=settings.issuer, audience=settings.audience, scopes=settings.required_scopes,
                      redirect_uri=public_url + CALLBACK_PATH, data_dir=config.files.data_dir)
    by_redirect = urlsplit(public_url).scheme == "https" or is_loopback_url(public_url)
    logger.info("Web app: on at /api/web, sign-in with MCP Gate "
                + (f"(back to {public_url})" if by_redirect else
                   f"by pasted token only: {public_url} is plain http, and MCP Gate sends people back only to "
                   "https or this computer. Set MORPHYARD_PUBLIC_URL to an https address for its sign-in page"))
    return SignIn(auth, gate, public_url)
