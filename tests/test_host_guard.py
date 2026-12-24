"""Without sign-in, the server answers only at names another website cannot own (DNS rebinding)."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from test_tool_policy import (  # noqa: F401 - fixtures
    FakeGate,
    _build_app,
    _no_tool_policy_left_over,
    _token,
    rsa_key,
)
from test_web_api import WEB, bearer, open_app

from src.config.model import AuthConfig, WebConfig

INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
MCP = {"Accept": "application/json, text/event-stream"}


def mcp(c, host, **headers):
    return c.post("/mcp", json=INITIALIZE, headers={**MCP, "Host": host, **headers}).status_code


@pytest.fixture
def standalone(monkeypatch, tmp_path):
    from src.config import model
    make = model.ConfigModel

    def with_addresses(**kwargs):
        kwargs["auth"] = AuthConfig(enabled=False, base_url="http://docs.example.com:5055")
        kwargs["files"].public_url = "https://files.example.com"
        return make(**kwargs)

    monkeypatch.setattr(model, "ConfigModel", with_addresses)
    with TestClient(open_app(monkeypatch, tmp_path), headers=WEB) as c:
        yield c


@pytest.mark.parametrize("host", [
    "127.0.0.1:5055", "192.0.2.7", "[::1]:5055", "localhost:5055", "morphyard:5055", "nas.local", "host.docker.internal",
    "app.localhost", "nas.home.arpa", "docs.example.com:5055", "DOCS.example.com.", "files.example.com"])
def test_tc_host_001_addresses_local_names_and_the_configured_ones_are_served(standalone, host):
    assert mcp(standalone, host) == 200
    assert standalone.get("/", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", [
    "evil.example", "evil.example:5055", "127.0.0.1.evil.example", "docs.example.com.evil.example", "www.evillocal",
    "sub.docs.example.com", "localhost.evil.example", "[broken", ""])
def test_tc_host_002_a_name_someone_else_could_own_is_refused_everywhere(standalone, host):
    assert mcp(standalone, host) == 421
    for path in ("/", "/api/web/tools", "/docs"):
        r = standalone.get(path, headers={"Host": host})
        assert (r.status_code, r.json()["error"]) == (421, "host_not_allowed")
    assert standalone.post("/api/web/files", content=b"x", headers={"Host": host, "X-File-Name": "a"}).status_code == 421


def test_tc_host_003_health_answers_at_any_name(standalone):
    assert standalone.get("/health", headers={"Host": "probe.example"}).status_code == 200


def test_tc_host_004_with_sign_in_every_name_works_as_before(monkeypatch, tmp_path, rsa_key):  # noqa: F811
    app = _build_app(monkeypatch, rsa_key, FakeGate(), tmp_path)
    with TestClient(app, headers=WEB) as c:
        token = bearer(_token(rsa_key))
        assert mcp(c, "proxy.example", **token) == 200
        assert c.get("/api/web/tools", headers={"Host": "proxy.example", **token}).status_code == 200


def test_tc_host_005_a_web_app_without_sign_in_is_guarded_and_mcp_is_as_before(
        monkeypatch, tmp_path, rsa_key):  # noqa: F811
    app = _build_app(monkeypatch, rsa_key, FakeGate(), tmp_path, web=WebConfig(sign_in="off"))
    with TestClient(app, headers=WEB) as c:
        assert c.get("/api/web/tools", headers={"Host": "evil.example"}).status_code == 421
        assert c.get("/api/web/tools", headers={"Host": "192.0.2.7"}).status_code == 200
        assert mcp(c, "proxy.example", **bearer(_token(rsa_key))) == 200
        assert mcp(c, "proxy.example") == 401
