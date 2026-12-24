"""Signing in to the web app: through MCP Gate, with a pasted token, and not at all.

The real app and real token checks. `Gate` stands in for MCP Gate's OAuth endpoints and is as strict as
the original: PKCE, client secret, single-use codes, and a refresh token used twice ends the grant.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import stat
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt
import pytest
from starlette.testclient import TestClient
from test_tool_policy import (  # noqa: F401 - fixtures
    AUDIENCE,
    BASE_URL,
    ISSUER,
    FakeGate,
    _build_app,
    _hashes,
    _no_tool_policy_left_over,
    _token,
    rsa_key,
)
from test_web_api import WEB, bearer, error, finish, pdf, start, upload

from src.api.web import sign_in as sign_in_module
from src.config.model import WebConfig

HTTPS = "https://files.example"


class Gate:
    def __init__(self, key):
        self.key = key
        self.clients: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}
        self.refresh: dict[str, str] = {}     # refresh token -> "live" | "used" | "revoked"
        self.approve = True
        self.down = False
        self.lifetime = 900
        self.delay = 0.0
        self.token_calls: list[str] = []

    def access(self):
        now = int(time.time())
        return jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "u-1", "name": "alice", "iat": now,
                           "exp": now + self.lifetime, "jti": f"j-{len(self.token_calls)}", "scope": "mcp:tools",
                           "client_id": "mcpc_1", "token_use": "access"}, self.key, algorithm="RS256")

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        path, q = request.url.path, dict(request.url.params)
        if path == "/oauth/register":
            body = json.loads(request.content)
            client_id = f"mcpc_{len(self.clients) + 1}"
            self.clients[client_id] = {**body, "secret": f"secret-{client_id}"}
            return httpx.Response(201, json={"client_id": client_id, "client_secret": f"secret-{client_id}"})
        if path == "/oauth/authorize":
            client = self.clients.get(q["client_id"])
            if client is None:
                return httpx.Response(400, json={"error": "invalid_client"})
            if not self.approve:
                return httpx.Response(403, json={"error": "access_denied"})
            assert q["redirect_uri"] in client["redirect_uris"] and q["resource"] == AUDIENCE
            return httpx.Response(302, headers={"location": "/consent?rid=x"})
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        basic = base64.b64decode(request.headers["authorization"].split()[1]).decode().split(":")
        if self.clients.get(basic[0], {}).get("secret") != basic[1]:
            return httpx.Response(401, json={"error": "invalid_client"})
        if path == "/oauth/revoke":
            self.refresh[form["token"]] = "revoked"
            return httpx.Response(200, json={})
        assert path == "/oauth/token" and form["resource"] == AUDIENCE
        self.token_calls.append(form["grant_type"])
        if form["grant_type"] == "authorization_code":
            asked = self.codes.pop(form["code"], None)
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            if asked is None or asked["code_challenge"] != base64.urlsafe_b64encode(digest).rstrip(b"=").decode() \
                    or asked["redirect_uri"] != form["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
        else:
            await asyncio.sleep(self.delay)
            if self.refresh.get(form["refresh_token"]) != "live":
                self.refresh = dict.fromkeys(self.refresh, "revoked")
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refresh[form["refresh_token"]] = "used"
        new = f"r-{len(self.refresh)}"
        self.refresh[new] = "live"
        return httpx.Response(200, json={"access_token": self.access(), "refresh_token": new})

    def consent(self, url: str) -> str:
        """The person agrees: MCP Gate's redirect back, as a path of the app."""
        asked = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        code = f"code-{len(self.codes)}-{asked['state'][:4]}"
        self.codes[code] = asked
        return urlsplit(asked["redirect_uri"]).path + "?" + urlencode({"code": code, "state": asked["state"]})


@pytest.fixture
def gate(rsa_key):  # noqa: F811
    return Gate(rsa_key)


@pytest.fixture
def make(monkeypatch, rsa_key, tmp_path, gate):  # noqa: F811
    """Build the app with `gate` behind its sign-in."""
    def build(public_url=HTTPS, **web):
        app = _build_app(monkeypatch, rsa_key, FakeGate(), tmp_path, enabled=False, public_url=public_url,
                         web=WebConfig(**web))
        inner = app
        while not hasattr(inner, "state"):
            inner = inner.app
        sign_in = inner.state.web_sign_in
        if sign_in is not None:
            sign_in.gate._http = httpx.AsyncClient(transport=httpx.MockTransport(gate))
        return app, sign_in
    return build


def client(app, base_url=HTTPS):
    return TestClient(app, base_url=base_url, headers=WEB, follow_redirects=False)


def go(c, gate, next_path="/"):
    """Sign in through MCP Gate; the final redirect's response."""
    r = c.get("/api/web/sign-in", params={"next": next_path})
    assert r.headers["location"].startswith(f"{ISSUER}/oauth/authorize?"), r.headers["location"]
    return c.get(gate.consent(r.headers["location"]))


def who(c):
    return c.get("/api/web/session").json()["user"]


# -- through MCP Gate -------------------------------------------------------------------------------


def test_sign_in_through_mcp_gate(make, gate, tmp_path):
    """TC-WSI-001: the first sign-in registers a confidential client, goes to MCP Gate with PKCE, comes
    back to the page asked for, and the session runs tools; no token ever reaches the browser."""
    app, _ = make()
    with client(app) as c:
        before = c.get("/api/web/session").json()
        assert before["sign_in_required"] and before["ways"] == ["mcp_gate", "token"] and before["user"] is None
        assert error(c.get("/api/web/tools")) == (401, "sign_in_required")
        r = go(c, gate, "/tools/pdf_merge?a=1")
        assert (r.status_code, r.headers["location"]) == (303, "/tools/pdf_merge?a=1")
        cookies = [h.lower() for h in r.headers.get_list("set-cookie")]
        [session] = [h for h in cookies if h.startswith("__host-morphyard_session=")]
        assert all(flag in session for flag in ("httponly", "secure", "samesite=strict", "path=/"))
        assert "eyj" not in str(cookies)  # no JWT in a cookie
        assert who(c) == {"name": "alice"} and "eyJ" not in c.get("/api/web/session").text
        f = upload(c, pdf())
        assert finish(c, start(c, "pdf_rotate", [f["file_id"]], {"degrees": 90}))["status"] == "completed"
    [registered] = gate.clients.values()
    assert registered["token_endpoint_auth_method"] == "client_secret_basic"
    assert registered["redirect_uris"] == [f"{HTTPS}/api/web/sign-in/callback"]
    saved = tmp_path / "web_client.json"
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert "eyJ" not in saved.read_text()


def test_the_registration_survives_a_restart_and_is_renewed_when_unusable(make, gate, tmp_path):
    """TC-WSI-002: a restart keeps the client; a lost or damaged file, another callback address, or an
    MCP Gate that no longer knows the client each lead to a new registration, not to a dead end."""
    for expected, prepare in [
        (1, lambda: None),
        (1, lambda: None),
        (2, lambda: (tmp_path / "web_client.json").unlink()),
        (3, lambda: (tmp_path / "web_client.json").write_text("{broken")),
        (4, lambda: setattr(gate, "clients", {f"other-{n}": {} for n in range(3)})),
    ]:
        prepare()
        app, _ = make()
        with client(app) as c:
            go(c, gate)
            assert who(c) == {"name": "alice"}
        assert len(gate.clients) == expected
    app, _ = make(public_url="https://moved.example")
    with client(app, "https://moved.example") as c:
        go(c, gate)
        assert who(c) == {"name": "alice"} and len(gate.clients) == 5


@pytest.mark.parametrize("prepare, code", [
    (lambda gate: setattr(gate, "approve", False), "client_not_approved"),
    (lambda gate: setattr(gate, "down", True), "mcp_gate_unreachable"),
])
def test_a_sign_in_that_cannot_start_comes_back_with_the_reason(make, gate, prepare, code):
    """TC-WSI-003: an unapproved client or an absent MCP Gate sends the person back to the app with a
    code instead of leaving them on an error page."""
    prepare(gate)
    app, _ = make()
    with client(app) as c:
        r = c.get("/api/web/sign-in")
        assert (r.status_code, r.headers["location"]) == (303, f"/?sign_in_error={code}")


def test_a_callback_this_browser_did_not_start_signs_nobody_in(make, gate):
    """TC-WSI-004: a callback made for another browser (login CSRF), a repeated one, a late one and one
    without a code are all refused."""
    app, sign_in = make()
    with client(app) as attacker:
        link = gate.consent(attacker.get("/api/web/sign-in").headers["location"])
        mine = dict(attacker.cookies)
        attacker.cookies.clear()
        r = attacker.get(link)
        assert r.headers["location"] == "/?sign_in_error=sign_in_expired" and who(attacker) is None
        attacker.cookies.update(mine)
        assert attacker.get(link).headers["location"] == "/"
        attacker.cookies.update(mine)
        assert attacker.get(link).headers["location"] == "/?sign_in_error=sign_in_expired"
        attacker.cookies.clear()
        url = attacker.get("/api/web/sign-in").headers["location"]
        for key, attempt in sign_in._attempts.items():
            sign_in._attempts[key] = sign_in_module.Attempt(attempt.verifier, "/", time.time() - 601)
        assert attacker.get(gate.consent(url)).headers["location"] == "/?sign_in_error=sign_in_expired"
        state = parse_qs(urlsplit(attacker.get("/api/web/sign-in").headers["location"]).query)["state"][0]
        r = attacker.get(f"/api/web/sign-in/callback?error=access_denied&state={state}")
        assert r.headers["location"] == "/?sign_in_error=sign_in_denied" and who(attacker) is None


def test_a_code_mcp_gate_refuses_signs_nobody_in(make, gate):
    """TC-WSI-005: a code MCP Gate does not accept ends in sign_in_failed."""
    app, _ = make()
    with client(app) as c:
        link = gate.consent(c.get("/api/web/sign-in").headers["location"])
        gate.codes.clear()
        assert c.get(link).headers["location"] == "/?sign_in_error=sign_in_failed" and who(c) is None


@pytest.mark.parametrize("path", ["https://evil.example", "//evil.example", "/\\evil.example", "evil", "/a\nb", ""])
def test_after_signing_in_only_a_path_of_this_site_is_opened(make, gate, path):
    """TC-WSI-006: `next` cannot lead to another site."""
    app, _ = make()
    with client(app) as c:
        assert go(c, gate, path).headers["location"] == "/"


def test_sign_ins_under_way_are_limited(make, gate, monkeypatch):
    """TC-WSI-007: starting sign-ins without end does not fill the memory; the oldest give way."""
    monkeypatch.setattr(sign_in_module, "MAX_ATTEMPTS", 3)
    app, sign_in = make()
    with client(app) as c:
        for _ in range(5):
            c.get("/api/web/sign-in")
        assert len(sign_in._attempts) == 3


# -- sessions ---------------------------------------------------------------------------------------


def test_an_access_token_is_renewed_once_for_requests_at_the_same_time(make, gate):
    """TC-WSI-008: with the access token about to expire, parallel requests share one renewal (a second
    use of the refresh token would end the whole sign-in), and the session goes on."""
    from concurrent.futures import ThreadPoolExecutor
    app, _ = make()
    gate.lifetime = 30
    with client(app) as c:
        go(c, gate)
        gate.lifetime, gate.delay = 900, 0.2
        with ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(lambda _: c.get("/api/web/tools").status_code, range(6)))
        assert codes == [200] * 6
        assert gate.token_calls == ["authorization_code", "refresh_token"]
        assert who(c) == {"name": "alice"}


def test_a_renewal_mcp_gate_refuses_ends_the_session(make, gate):
    """TC-WSI-009: when the grant was revoked in MCP Gate the next renewal signs the person out."""
    app, _ = make()
    gate.lifetime = 30
    with client(app) as c:
        go(c, gate)
        gate.refresh = dict.fromkeys(gate.refresh, "revoked")
        assert error(c.get("/api/web/tools")) == (401, "sign_in_required")


def test_mcp_gate_being_away_does_not_sign_people_out_at_once(make, gate):
    """TC-WSI-010: a renewal that cannot reach MCP Gate keeps the session while the access token is
    valid, and works again when MCP Gate is back."""
    app, _ = make()
    gate.lifetime = 30
    with client(app) as c:
        go(c, gate)
        gate.down = True
        assert c.get("/api/web/tools").status_code == 200
        gate.down = False
        assert c.get("/api/web/tools").status_code == 200
        assert gate.token_calls[-1] == "refresh_token"


def test_signing_out_ends_the_session_here_and_in_mcp_gate(make, gate):
    """TC-WSI-011: after signing out a copy of the cookie opens nothing, and the refresh token is revoked;
    signing out works while MCP Gate is away."""
    app, _ = make()
    with client(app) as c:
        go(c, gate)
        copy = dict(c.cookies)
        assert c.delete("/api/web/session").json()["user"] is None
        c.cookies.update(copy)
        assert who(c) is None and set(gate.refresh.values()) == {"revoked"}
        go(c, gate)
        gate.down = True
        assert c.delete("/api/web/session").status_code == 200
        gate.down = False
        assert who(c) is None


def test_signing_in_again_ends_the_session_before(make, gate, rsa_key):  # noqa: F811
    """TC-WSI-021: a browser that signs in while it has a session does not leave the old one, nor its
    refresh token in MCP Gate, behind; a sign-in that fails leaves it alone."""
    app, sign_in = make()
    with client(app) as c:
        go(c, gate)
        assert c.post("/api/web/session", json={"token": "wrong"}).status_code == 401
        assert who(c) == {"name": "alice"} and list(gate.refresh.values()) == ["live"]
        go(c, gate)
        assert list(gate.refresh.values()) == ["revoked", "live"] and len(sign_in._sessions) == 1
        c.post("/api/web/session", json={"token": _token(rsa_key)})
        assert list(gate.refresh.values()) == ["revoked", "revoked"] and len(sign_in._sessions) == 1


def test_a_token_revoked_in_mcp_gate_ends_the_session(make, gate, monkeypatch):
    """TC-WSI-012: the session's token is checked against the revocation feed on every request."""
    from src.auth import fastmcp_verifier
    app, _ = make()
    with client(app) as c:
        go(c, gate)
        assert c.get("/api/web/tools").status_code == 200
        monkeypatch.setattr(fastmcp_verifier, "check_revoked", lambda jti: "revoked")
        assert error(c.get("/api/web/tools")) == (401, "sign_in_required")


def test_a_session_ends_after_its_time(make, gate, monkeypatch):
    """TC-WSI-013: a session ends 12 hours after signing in, however often it was renewed."""
    app, sign_in = make()
    with client(app) as c:
        go(c, gate)
        [session] = sign_in._sessions.values()
        assert 11.9 * 3600 < session.ends_at - time.time() <= 12 * 3600
        session.ends_at = time.time() - 1
        assert who(c) is None and not sign_in._sessions


def test_changes_made_with_the_session_cookie_need_the_web_header(make, gate):
    """TC-WSI-014: another site can make the browser send its cookie, not the header; that also holds for
    signing in and out. A bearer token needs no header."""
    app, _ = make()
    with client(app) as c:
        go(c, gate)
        for method, path in (("POST", "/files"), ("POST", "/jobs"), ("DELETE", "/jobs/j_x"),
                             ("POST", "/session"), ("DELETE", "/session")):
            r = c.request(method, "/api/web" + path, headers={"X-Morphyard-Web": ""}, content=b"{}")
            assert error(r) == (403, "web_header_required"), path
        assert who(c) == {"name": "alice"}
        r = c.post("/api/web/files", content=pdf(), headers={"X-Morphyard-Web": "", **bearer(gate.access())})
        assert r.status_code == 201


# -- a pasted token ---------------------------------------------------------------------------------


def test_plain_http_on_a_lan_offers_only_a_pasted_token(make, gate, rsa_key):  # noqa: F811
    """TC-WSI-015: MCP Gate sends nobody back to plain http, so only pasting is offered; the session
    ends when the token does, and signing out leaves the token itself alone."""
    app, sign_in = make(public_url=BASE_URL)
    with client(app, BASE_URL) as c:
        assert c.get("/api/web/session").json()["ways"] == ["token"]
        r = c.get("/api/web/sign-in")
        assert r.headers["location"] == "/?sign_in_error=mcp_gate_sign_in_unavailable"
        r = c.post("/api/web/session", json={"token": _token(rsa_key)})
        assert r.status_code == 200 and r.json()["user"] == {"name": "alice"}
        cookie = r.headers["set-cookie"].lower()
        assert cookie.startswith("morphyard_session=") and "httponly" in cookie and "samesite=strict" in cookie
        [session] = sign_in._sessions.values()
        assert session.ends_at == session.access.expires_at
        f = upload(c, pdf())
        assert c.get(f["download"]).content == pdf()
        c.delete("/api/web/session")
        assert who(c) is None and gate.refresh == {} and gate.token_calls == []
    with client(app, "http://127.0.0.1:5050") as c:  # opened on the server itself: still nowhere to come back to
        assert c.get("/api/web/session").json()["ways"] == ["token"]


def test_a_pasted_token_that_is_not_valid_is_refused_and_not_logged(make, rsa_key, caplog_loguru):  # noqa: F811
    """TC-WSI-016: a wrong token, one for another service, or something else entirely is refused without
    being repeated."""
    other = jwt.encode({"iss": ISSUER, "aud": "http://other/mcp", "sub": "a", "exp": int(time.time()) + 60,
                        "jti": "j"}, rsa_key, algorithm="RS256")
    app, _ = make()
    with client(app) as c:
        for token in ("not-a-token-xyzzy", other):
            r = c.post("/api/web/session", json={"token": token})
            assert error(r) == (401, "invalid_token") and token not in r.text
        r = c.post("/api/web/session", json={"tokn": "not-a-token-xyzzy"})
        assert error(r) == (400, "invalid_request") and "xyzzy" not in r.text
        assert error(c.post("/api/web/session", content=b"x" * 40_000)) == (401, "invalid_token")
    assert "xyzzy" not in "".join(caplog_loguru) and other not in "".join(caplog_loguru)


# -- addresses --------------------------------------------------------------------------------------


def test_on_this_computer_the_sign_in_moves_to_the_registered_address(make, gate):
    """TC-WSI-017: opened as 127.0.0.1 with localhost configured, the sign-in moves to localhost once (its
    cookie is needed there); a proxy that always sends another Host does not make it go round."""
    app, _ = make(public_url="http://localhost:5050")
    with client(app, "http://127.0.0.1:5050") as c:
        assert c.get("/api/web/session").json()["ways"] == ["mcp_gate", "token"]
        r = c.get("/api/web/sign-in?next=/x")
        assert r.headers["location"] == "http://localhost:5050/api/web/sign-in?moved=1&next=%2Fx"
        assert c.get("/api/web/sign-in?moved=1").headers["location"].startswith(ISSUER)
    with client(app, "http://192.168.1.5:5050") as c:
        assert c.get("/api/web/session").json()["ways"] == ["token"]


# -- no sign-in -------------------------------------------------------------------------------------


def test_sign_in_can_be_switched_off_for_the_web_app_alone(make, gate, caplog_loguru):
    """TC-WSI-018: web.sign_in off: the web app opens for everyone, each browser with its own files; /mcp
    still asks for a token; the start says so in a warning. It ships as auto."""
    import pathlib

    import yaml
    raw = yaml.safe_load((pathlib.Path(__file__).parent.parent / "config" / "config.yaml").read_text("utf-8"))
    assert raw["web"]["sign_in"] == "${MORPHYARD_WEB_SIGN_IN:-auto}"
    app, _ = make(sign_in="off")
    assert any("sign-in is OFF" in m for m in caplog_loguru)
    with client(app) as c:
        assert c.get("/api/web/session").json() == {"sign_in_required": False, "ways": [], "user": None,
                                                    "ends_at": None}
        f = upload(c, pdf())
        c.cookies.clear()
        assert error(c.get(f["download"])) == (404, "file_not_found")
        assert error(c.post("/api/web/session", json={"token": "x"})) == (404, "sign_in_off")
        assert c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401


def test_without_sign_in_only_approved_tools_that_need_no_scope_run(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WSI-019: with the tool policy on and the web sign-in off, a tool MCP Gate has not approved or
    that needs a scope stays closed to people who did not sign in."""
    policy = FakeGate()
    app = _build_app(monkeypatch, rsa_key, policy, tmp_path, web=WebConfig(sign_in="off"))
    policy.approved = {h for n, h in _hashes().items() if n != "pdf_watermark"}
    policy.policy(tool_scopes={"pdf_compress": {"any_of": ["morphyard:write"], "challenge": "morphyard:write"}})
    with TestClient(app, base_url=BASE_URL, headers=WEB) as c:
        f = upload(c, pdf())["file_id"]
        assert error(start(c, "pdf_watermark", [f], {"text": "x"})) == (404, "tool_not_available")
        assert error(start(c, "pdf_compress", [f])) == (403, "tool_needs_scope")
        assert finish(c, start(c, "pdf_rotate", [f], {"degrees": 90}))["status"] == "completed"


def test_the_access_log_shows_no_sign_in_code():
    """TC-WSI-020: the code and state in the callback address are cut from uvicorn's access log."""
    from src.api.router.files import _RedactFileQueries
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s %s %s %s %s",
                               ("1.2.3.4", "GET", "/api/web/sign-in/callback?code=abc&state=def", "1.1", 303), None)
    _RedactFileQueries().filter(record)
    assert "abc" not in record.getMessage() and "/api/web/sign-in/callback" in record.getMessage()
