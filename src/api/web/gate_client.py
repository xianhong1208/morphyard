"""Morphyard as an OAuth client of MCP Gate, for signing people in to the web app.

The authorization code flow with PKCE, by the server on the browser's behalf (a "backend for
frontend"): the browser never holds a token. MCP Gate gives a secret to a client that registers
itself, so nobody has to set one up: the first sign-in registers Morphyard and keeps the client in
`<files.data_dir>/web_client.json` (mode 600). It registers again when that file is gone, MCP Gate no
longer knows the client, or the issuer or callback address changed. When MCP Gate does not approve
new clients by itself, an admin approves "Morphyard web app" once in its console.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from src.domain.exceptions import DomainException
from src.log import get_logger

logger = get_logger("auth")

CLIENT_FILE = "web_client.json"
CLIENT_NAME = "Morphyard web app"
REQUEST_TIMEOUT_SEC = 10.0


class GateUnreachable(DomainException):
    def __init__(self, reason: str):
        logger.warning(f"[web sign-in] MCP Gate did not answer as expected: {reason}")
        super().__init__("MCP Gate cannot be reached right now. Try again shortly.", "mcp_gate_unreachable")


class GrantRefused(DomainException):
    """MCP Gate refused the code or the refresh token: the person has to sign in again."""

    def __init__(self, error: str):
        logger.info(f"[web sign-in] MCP Gate refused a token request: {error}")
        super().__init__("The sign-in is no longer valid. Sign in again.", "sign_in_required")
        self.oauth_error = error


@dataclass(frozen=True)
class Tokens:
    access: str
    refresh: str | None


class GateClient:
    def __init__(self, *, issuer: str, audience: str, scopes: list[str], redirect_uri: str,
                 data_dir: str | os.PathLike, http: httpx.AsyncClient | None = None):
        self.issuer = issuer.rstrip("/")
        self.audience = audience
        self.scopes = scopes
        self.redirect_uri = redirect_uri
        self._file = Path(data_dir) / CLIENT_FILE
        self._http = http or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SEC)
        self._registering = asyncio.Lock()
        self._client = self._load()

    # ------------------------------------------------------------ the registered client

    def _load(self) -> dict[str, str] | None:
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
            if (saved["issuer"], saved["redirect_uri"]) == (self.issuer, self.redirect_uri):
                return {"client_id": str(saved["client_id"]), "client_secret": str(saved["client_secret"])}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.warning(f"[web sign-in] {self._file} cannot be used ({type(e).__name__}); "
                           "registering with MCP Gate again at the next sign-in")
        return None

    def _save(self, client: dict[str, str]) -> None:
        tmp = self._file.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"issuer": self.issuer, "redirect_uri": self.redirect_uri, **client}, f)
        os.replace(tmp, self._file)

    async def _registered(self, not_this: str | None = None) -> dict[str, str]:
        """The client to use; registers one when there is none, or only `not_this`, which MCP Gate
        does not know."""
        async with self._registering:
            if self._client is not None and self._client["client_id"] != not_this:
                return self._client
            r = await self._send("POST", "/oauth/register", json={
                "client_name": CLIENT_NAME, "redirect_uris": [self.redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                "token_endpoint_auth_method": "client_secret_basic", "application_type": "web",
            })
            body = _json(r)
            if r.status_code != 201 or not body.get("client_id") or not body.get("client_secret"):
                raise GateUnreachable(f"registration answered {r.status_code} {body.get('error')}")
            self._client = {"client_id": body["client_id"], "client_secret": body["client_secret"]}
            self._save(self._client)
            logger.info(f"[web sign-in] registered with MCP Gate as {body['client_id']}")
            return self._client

    # ------------------------------------------------------------ the flow

    async def authorize_url(self, *, state: str, challenge: str) -> str:
        """Where to send the browser. MCP Gate is asked first: it answers a client it does not know,
        or has not approved, with an error page of its own, and the person would be stuck there."""
        client = await self._registered()
        for attempt in (0, 1):
            url = f"{self.issuer}/oauth/authorize?" + urlencode({
                "response_type": "code", "client_id": client["client_id"],
                "redirect_uri": self.redirect_uri, "state": state, "resource": self.audience,
                "code_challenge": challenge, "code_challenge_method": "S256",
                **({"scope": " ".join(self.scopes)} if self.scopes else {}),
            })
            r = await self._send("GET", url)
            if r.is_redirect:
                return url
            error = _json(r).get("error")
            if error == "invalid_client" and attempt == 0:
                client = await self._registered(not_this=client["client_id"])
                continue
            if error == "access_denied":
                raise DomainException(
                    f'An MCP Gate admin has to approve the client "{CLIENT_NAME}" first (OAuth Clients).',
                    "client_not_approved")
            break
        raise GateUnreachable(f"the authorization endpoint answered {r.status_code} {error}")

    async def redeem(self, code: str, verifier: str) -> Tokens:
        return await self._token({"grant_type": "authorization_code", "code": code,
                                  "redirect_uri": self.redirect_uri, "code_verifier": verifier})

    async def refresh(self, refresh_token: str) -> Tokens:
        return await self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    async def _token(self, form: dict[str, str]) -> Tokens:
        client = await self._registered()
        r = await self._send("POST", "/oauth/token", data={**form, "resource": self.audience},
                             auth=(client["client_id"], client["client_secret"]))
        body = _json(r)
        if r.status_code in (400, 401):
            raise GrantRefused(str(body.get("error")))
        if r.status_code != 200 or not body.get("access_token"):
            raise GateUnreachable(f"the token endpoint answered {r.status_code}")
        return Tokens(access=body["access_token"], refresh=body.get("refresh_token"))

    async def revoke(self, token: str) -> None:
        """Signing out: MCP Gate revokes the refresh token and the access tokens made from it."""
        client = await self._registered()
        r = await self._send("POST", "/oauth/revoke", data={"token": token},
                             auth=(client["client_id"], client["client_secret"]))
        if r.status_code != 200:
            raise GateUnreachable(f"the revocation endpoint answered {r.status_code}")

    async def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = path if path.startswith(self.issuer) else self.issuer + path
        try:
            return await self._http.request(method, url, follow_redirects=False, **kwargs)
        except httpx.HTTPError as e:
            raise GateUnreachable(type(e).__name__) from None

    async def aclose(self) -> None:
        await self._http.aclose()


def _json(r: httpx.Response) -> dict[str, Any]:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
