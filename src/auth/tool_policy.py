"""MCP Gate tool approvals, access rules, quotas and call reports on Morphyard's tools (opt-in, off by default).

With ``auth.tool_policy.enabled`` (``MORPHYARD_TOOL_POLICY_ENABLED=true``) Morphyard runs MCP Gate's own
server-side middleware:

* ``MCPGateToolPinning`` (a FastMCP middleware) lists and runs only the tool definitions an admin approved
  in the MCP Gate console, reports new or changed ones so they wait there as pending, and applies the
  server's access rules to each token: a tool denied to the caller is hidden and refused like an unknown
  tool; a tool that needs a scope the token lacks is listed and its call refused naming the scope. It
  also refuses a call over one of the server's quotas (MCP Gate 1.7).
* ``MCPGateToolAudit`` (a FastMCP middleware, outside the one above) reports every tool call to MCP Gate
  in the background: tool, token id, outcome, start and duration, never arguments or results. MCP Gate's
  daily quota counts come from these reports.
* ``MCPGateScopeGate`` (an ASGI middleware in front of FastMCP) answers that last case with HTTP 403
  ``insufficient_scope`` so a client that supports step-up asks the user for the scope and retries.

All three come from ``src/auth/mcp_gate_hooks.py``, an unmodified copy of MCP Gate's
``examples/mcp_gate_hooks.py`` (see ``HOOKS_SOURCE``). Its tests reproduce MCP Gate's golden vectors
(``tests/fixtures/mcp_gate/``), so the hashes and verdicts here are exactly MCP Gate's. To update it,
copy the newer file and both fixtures from MCP Gate and run the tests.

The policy feed (``POST <issuer>/oauth/policy``) and the reports take the same resource-server client
as the revocation feed, so its credentials are ``auth.revocation.client_id`` / ``client_secret`` whether
or not the revocation feed itself is enabled. The last policy received is cached in
``<files.data_dir>/mcp_gate_policy.json`` (mode 600), so a restart while MCP Gate is down keeps it.
``fail_mode`` decides what happens before any policy was received: ``closed`` (default, as MCP Gate
recommends) hides every tool, ``open`` lists and runs every tool until the first answer.

A pipeline runs other tools as steps; each step is checked, counted against the quotas and reported as if
its tool were called directly, so neither a rule nor a quota can be bypassed through ``pipeline``. A run
from the web app (``src/api/web/runs.py``) passes the same checks through ``ToolPolicy.run_call``.
"""

from __future__ import annotations

import copy
import os
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Iterable, Iterator, Mapping, Optional, TypeVar

import httpx
from fastmcp.exceptions import ToolError
from starlette.middleware import Middleware

from src.auth import mcp_gate_hooks as hooks
from src.domain.exceptions import DomainException
from src.log import get_logger

logger = get_logger("auth")

T = TypeVar("T")

HOOKS_SOURCE = "xianhong1208/MCP_Gate examples/mcp_gate_hooks.py at e849cb3 (MCP Gate 1.7 development)"
CACHE_FILE_NAME = "mcp_gate_policy.json"
FAIL_OPEN = "open"
FAIL_CLOSED = "closed"
REQUEST_TIMEOUT_SEC = 10.0


class PolicyFeedClient:
    """The part of ``MCPGateVerifier`` that the middleware uses: MCP Gate's URL, this server's
    audience and an authenticated form POST with the resource-server client.

    Morphyard keeps its own token verifier and revocation poller (``src/auth/revocation.py``), so it
    gives the middleware this small client instead of a second verifier.
    """

    def __init__(self, *, issuer: str, audience: str, client_id: str, client_secret: str,
                 http_client: Optional[httpx.AsyncClient] = None):
        self.center = issuer.rstrip("/")
        self.audience = audience
        self.client_id = client_id
        self._client_secret = client_secret
        self._own_client = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SEC)

    async def _post(self, path: str, form: dict) -> dict:
        r = await self._http.post(f"{self.center}{path}",
                                  data={"client_id": self.client_id,
                                        "client_secret": self._client_secret, **form})
        r.raise_for_status()
        return r.json()

    async def aclose(self) -> None:
        if self._own_client:
            await self._http.aclose()


class StepCalls:
    """The steps of one accepted pipeline: each is already counted against the quotas, and reported to MCP
    Gate as a call of its own tool once it ran."""

    def __init__(self, audit: hooks.MCPGateToolAudit, claims: Optional[Mapping[str, Any]],
                 names: list[str], counted: list):
        self._audit = audit
        self._claims = claims
        self._names = names
        self._not_run = dict(enumerate(counted, start=1))

    @contextmanager
    def step(self, number: int) -> Iterator[None]:
        """Around the run of step ``number`` (1-based)."""
        counted = self._not_run.pop(number, None)
        started, clock = time.time(), time.perf_counter()
        outcome, reason = "ok", None
        try:
            yield
        except BaseException as e:
            outcome, reason = hooks._call_outcome(e)
            raise
        finally:
            self._audit.record(self._claims, self._names[number - 1], outcome, reason, started_at=started,
                               duration_ms=round((time.perf_counter() - clock) * 1000), counted=counted)

    def close(self) -> None:
        """No more steps will run. A step that never ran is not a call: ``ToolQuotas`` takes a "reported"
        call out of this process's daily count at the next poll, and MCP Gate never hears of this one."""
        while self._not_run:
            self._not_run.popitem()[1].state = "reported"


class ToolPolicy:
    """The audit and pinning middleware, their client, and the ASGI step-up gate for one FastMCP server."""

    def __init__(self, *, feed: PolicyFeedClient, cache_file: str, fail_mode: str,
                 poll_interval: float):
        self.feed = feed
        self.fail_mode = fail_mode
        self.pinning = hooks.MCPGateToolPinning(
            feed, cache_file=cache_file, fail_open=fail_mode == FAIL_OPEN,
            poll_interval=poll_interval)
        self.audit = hooks.MCPGateToolAudit(feed)
        self.server: Any = None

    def install(self, mcp) -> list[Middleware]:
        """Add the audit and pinning middleware to ``mcp``; returns the ASGI middleware for ``mcp.http_app``."""
        self.server = mcp
        mcp.add_middleware(self.audit)  # first: it also reports the calls the pinning middleware refuses
        mcp.add_middleware(self.pinning)
        return [Middleware(hooks.MCPGateScopeGate, pinning=self.pinning, server=mcp,
                           audit=self.audit)]

    async def check_steps(self, tool_names: Iterable[str]) -> None:
        """Refuse a pipeline whose steps the caller could not call directly (ToolError naming the step).

        The same checks as ``tools/call``: the step's tool definition must be approved, a rule must not
        hide it from this token, and the token must carry one of its scopes.
        """
        pinning = self.pinning
        await pinning._ensure_started()
        claims = pinning._token_claims()
        names = list(tool_names)
        for number, name in enumerate(names, start=1):
            label = f"Step {number} of {len(names)} ({name})"
            tool = await self.server.get_tool(name) if self.server is not None else None
            digest = pinning._note(tool) if tool is not None else None
            if digest is None or not pinning.is_allowed(digest):
                logger.warning(f"Refused a pipeline step: tool {name!r} is not approved in MCP Gate "
                               f"({pinning.state})")
                raise hooks._refused(f"{label}: {hooks.NOT_AVAILABLE.format(name=name)}",
                                     "denied", "not_approved")
            verdict = pinning.access(name, claims)
            if verdict["decision"] == hooks.ACCESS_HIDDEN:
                logger.warning(f"Refused a pipeline step: tool {name!r} for client "
                               f"{(claims or {}).get('client_id')}: {verdict['reason']}")
                raise hooks._refused(f"{label}: {hooks.NOT_AVAILABLE.format(name=name)}",
                                     "denied", verdict["reason"])
            if verdict["decision"] == hooks.ACCESS_NEEDS_SCOPE:
                raise hooks._refused(f"{label}: {hooks.scope_refusal(name, verdict['challenge'], claims)}",
                                     "denied", verdict["reason"])

    async def listed(self, tool_names: Iterable[str]) -> dict[str, Optional[str]]:
        """The tools the caller's ``tools/list`` would show, with the scope a call still needs (None: may
        be called)."""
        pinning = self.pinning
        await pinning._ensure_started()
        claims = pinning._token_claims()
        shown: dict[str, Optional[str]] = {}
        for name in tool_names:
            tool = await self.server.get_tool(name) if self.server is not None else None
            digest = pinning._note(tool) if tool is not None else None
            if digest is None or not pinning.is_allowed(digest):
                continue
            verdict = pinning.access(name, claims)
            if verdict["decision"] != hooks.ACCESS_HIDDEN:
                shown[name] = verdict["challenge"] if verdict["decision"] == hooks.ACCESS_NEEDS_SCOPE else None
        return shown

    async def run_call(self, name: str, run: Callable[[], Awaitable[T]]) -> T:
        """Run ``run()`` as a direct call of the tool ``name`` that did not come through MCP.

        It passes the same two middleware as ``tools/call``, so approval, rules, scope and quotas are
        checked and the call is reported exactly alike. A refusal is a DomainException.
        """
        context = SimpleNamespace(message=SimpleNamespace(name=name, meta=None),
                                  fastmcp_context=SimpleNamespace(fastmcp=self.server))

        async def checked(ctx):
            return await self.pinning.on_call_tool(ctx, lambda _ctx: run())

        try:
            return await self.audit.on_call_tool(context, checked)
        except ToolError as e:
            outcome, reason = getattr(e, hooks._OUTCOME, (None, None))
            if outcome not in ("denied", "not_found"):
                raise  # the tool's own error
            code = {"quota_exceeded": "quota_exceeded",
                    "missing_scope": "tool_needs_scope"}.get(reason, "tool_not_available")
            raise DomainException(str(e), code) from None

    def count_steps(self, tool_names: Iterable[str]) -> StepCalls:
        """Count every step against the caller's quotas, or refuse the pipeline and count none of them
        (ToolError naming the first step without room)."""
        names = list(tool_names)
        claims = self.pinning._token_claims()
        quotas = (self.pinning._policy or {}).get("quotas") or []
        counted = [hooks._CountedCall() for _ in names]
        if quotas:
            # take() counts one call at a time, so all steps are tried on a copy first. Nothing here
            # awaits: no other call can use up the room in between.
            trial = copy.deepcopy(self.pinning.quotas)
            for number, name in enumerate(names, start=1):
                full = self._take(trial, quotas, claims, name, hooks._CountedCall())
                if full is not None:
                    logger.info(f"Refused a pipeline step for client {(claims or {}).get('client_id')}: {full}")
                    raise hooks._refused(f"Step {number} of {len(names)} ({name}): {full}",
                                         "denied", "quota_exceeded")
            for name, call in zip(names, counted):
                self._take(self.pinning.quotas, quotas, claims, name, call)
        return StepCalls(self.audit, claims, names, counted)

    @staticmethod
    def _take(counter: hooks.ToolQuotas, quotas: list, claims: Optional[Mapping[str, Any]], name: str,
              call: hooks._CountedCall) -> Optional[str]:
        """``take()`` for a step: its counts belong to ``call``, not to the pipeline call being answered."""
        current = hooks._current_call.set(call)
        try:
            return counter.take(quotas, claims or {}, name)
        finally:
            hooks._current_call.reset(current)

    def status(self) -> dict[str, Any]:
        """Health view: where the policy comes from and how much of it there is (no names, no hashes)."""
        pinning = self.pinning
        policy = pinning._policy
        access = pinning.access_policy
        state = pinning.state
        return {
            # "closed": no policy yet and fail_mode closed, so every tool is hidden.
            "status": "degraded" if state == "closed" else "healthy",
            "enabled": True,
            "state": state,
            "fail_mode": self.fail_mode,
            "poll_interval_sec": pinning.poll_interval,
            "approved_count": len(policy["approved"]) if policy else 0,
            "pending_count": len(policy["pending"]) if policy else 0,
            "access_rules": access is not None,
            "rule_count": len(access["rules"]) if access else 0,
            "scoped_tool_count": len(access["tool_scopes"]) if access else 0,
            "quota_count": len(policy["quotas"]) if policy else 0,
        }

    async def close(self) -> None:
        await self.pinning.close()
        await self.audit.close()  # sends the calls still waiting
        await self.feed.aclose()


# -- configuration ------------------------------------------------------------------


def build_tool_policy(config, *, issuer: Optional[str], audience: Optional[str],
                      env_refs: Optional[Mapping[str, str]] = None,
                      http_client: Optional[httpx.AsyncClient] = None) -> Optional[ToolPolicy]:
    """Build the tool policy from ``config.auth.tool_policy``; None when it is off (the default).

    Raises RuntimeError on a misconfiguration (on without authentication or without the resource-server
    client, a literal client secret) so the server refuses to start rather than run without the policy
    an admin believes is enforced.
    """
    auth = getattr(config, "auth", None)
    tp = getattr(auth, "tool_policy", None)
    if tp is None or not getattr(tp, "enabled", False):
        return None
    if not getattr(auth, "enabled", False) or not issuer or not audience:
        raise RuntimeError(
            "auth.tool_policy.enabled is true but authentication is disabled: access rules match the "
            "caller's token, so enable auth (AUTH_ENABLED=true) or turn the tool policy off")
    rev = getattr(auth, "revocation", None)
    client_id = (getattr(rev, "client_id", None) or "").strip()
    client_secret = (getattr(rev, "client_secret", None) or "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "auth.tool_policy.enabled is true but auth.revocation.client_id / client_secret are empty: "
            "the policy feed uses the revocation feed's resource-server client (register a confidential "
            "client in MCP Gate, bind it to this server, and set MORPHYARD_REVOCATION_CLIENT_ID / _SECRET)")
    if env_refs is not None and "auth.revocation.client_secret" not in env_refs:
        raise RuntimeError(
            "auth.revocation.client_secret must be an ${ENV_VAR} reference, not a literal value "
            "(e.g. client_secret: \"${MORPHYARD_REVOCATION_CLIENT_SECRET}\")")
    fail_mode = str(getattr(tp, "fail_mode", FAIL_CLOSED) or FAIL_CLOSED)  # the model allows open | closed
    files = getattr(config, "files", None)
    data_dir = Path(getattr(files, "data_dir", None) or "./data")
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    feed = PolicyFeedClient(issuer=str(issuer), audience=str(audience), client_id=client_id,
                            client_secret=client_secret, http_client=http_client)
    return ToolPolicy(feed=feed, cache_file=os.fspath(data_dir / CACHE_FILE_NAME),
                      fail_mode=fail_mode,
                      poll_interval=float(getattr(tp, "poll_interval_sec", 15) or 15))


# -- module state ---------------------------------------------------------------------

_tool_policy: Optional[ToolPolicy] = None


def set_tool_policy(tp: Optional[ToolPolicy]) -> None:
    global _tool_policy
    _tool_policy = tp


def get_tool_policy() -> Optional[ToolPolicy]:
    return _tool_policy


async def check_pipeline_steps(tool_names: Iterable[str]) -> None:
    """Refuse pipeline steps the caller may not call (no-op while the tool policy is off)."""
    tp = _tool_policy
    if tp is not None:
        await tp.check_steps(tool_names)


def count_pipeline_steps(tool_names: Iterable[str]) -> Optional[StepCalls]:
    """Count the steps of a pipeline about to run against the caller's quotas (None while the tool
    policy is off)."""
    tp = _tool_policy
    return tp.count_steps(tool_names) if tp is not None else None


async def listed_tools(tool_names: Iterable[str]) -> dict[str, Optional[str]]:
    """The tools the caller may see, with the scope a call still needs (all, None while the policy is off)."""
    tp = _tool_policy
    return await tp.listed(tool_names) if tp is not None else dict.fromkeys(tool_names)


async def run_tool_call(name: str, run: Callable[[], Awaitable[T]]) -> T:
    """Run a tool outside MCP under the tool policy (just ``run()`` while it is off)."""
    tp = _tool_policy
    return await tp.run_call(name, run) if tp is not None else await run()


def tool_policy_status() -> dict[str, Any]:
    """Health view of the tool policy (``{"status": "disabled"}`` when off)."""
    tp = _tool_policy
    if tp is None:
        return {"status": "disabled", "enabled": False}
    return tp.status()
