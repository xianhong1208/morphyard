"""One fixed key for /mcp, for a server that runs without MCP Gate (`auth.mcp_key`).

Clients send it as `Authorization: Bearer <key>`. It says "may use /mcp", not who is calling:
everybody with the key is the same person, the one MCP calls without authentication have always
been, so stored files and jobs stay reachable when a key is added or changed.
"""

from __future__ import annotations

import hmac
import re

from fastmcp.server.auth import AccessToken, TokenVerifier

from src.domain.operations.sources import ANONYMOUS_OWNER

MIN_KEY_CHARS = 16
_BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*")  # what may follow "Bearer " (RFC 6750, b64token)


class McpKeyVerifier(TokenVerifier):
    def __init__(self, key: str):
        super().__init__()
        self._key = key.encode()

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(token.encode(), self._key):
            return None
        return AccessToken(token=token, client_id="mcp-key", scopes=[], claims={"sub": ANONYMOUS_OWNER})


def resolve_mcp_key(config, env_refs=None) -> str | None:
    """The configured key, or None; raises on one that would not protect the server.

    The messages never contain the key.
    """
    key = (config.auth.mcp_key or "").strip()
    if not key:
        return None
    if env_refs is not None and "auth.mcp_key" not in env_refs:
        raise RuntimeError("auth.mcp_key must be an ${ENV_VAR} reference, not a literal value "
                           "(mcp_key: \"${MORPHYARD_MCP_KEY:-}\")")
    if config.auth.enabled:
        raise RuntimeError("MORPHYARD_MCP_KEY is for a server without MCP Gate, but AUTH_ENABLED is true (the default). "
                           "Set AUTH_ENABLED=false to use the key, or remove the key to use MCP Gate's tokens")
    if len(key) < MIN_KEY_CHARS or not _BEARER.fullmatch(key):
        raise RuntimeError(f"MORPHYARD_MCP_KEY must have at least {MIN_KEY_CHARS} characters, only letters, digits and "
                           "- . _ ~ + / (and = at the end). Make one with: openssl rand -hex 32")
    return key
