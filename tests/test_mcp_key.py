"""A fixed key for /mcp on a server without MCP Gate (MORPHYARD_MCP_KEY, #116)."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from test_tool_policy import (  # noqa: F401 - _no_tool_policy_left_over is a fixture
    BASE_URL,
    SNAPSHOT_NAMES,
    _call,
    _names,
    _no_tool_policy_left_over,
    _rpc,
)
from test_web_api import WEB, open_app, pdf, upload

from src.config.config_manager import Config
from src.config.model import AuthConfig, ConfigModel
from src.domain.files import get_runtime
from src.domain.operations.sources import ANONYMOUS_OWNER

KEY = "k3y-for.tests_only~0123456789+/=="


@pytest.fixture
def client(monkeypatch, tmp_path):
    with TestClient(open_app(monkeypatch, tmp_path, mcp_key=KEY), base_url=BASE_URL) as c:
        yield c


def test_tc_key_001_the_key_opens_mcp(client):
    assert _names(client, KEY) == SNAPSHOT_NAMES
    r = _call(client, KEY, "list_supported_conversions")
    assert r.status_code == 200 and not r.json()["result"].get("isError")


@pytest.mark.parametrize("authorization", [
    None, "", "Bearer", "Bearer ", f"Bearer {KEY[:-1]}", f"Bearer {KEY}x", f"Bearer {KEY.upper()}", f"Basic {KEY}", KEY,
    "Bearer kéy".encode("latin-1")])
def test_tc_key_002_without_the_exact_key_mcp_answers_401(client, authorization):
    headers = {"Accept": "application/json, text/event-stream"}
    if authorization is not None:
        headers["Authorization"] = authorization
    for method in ("POST", "GET", "DELETE"):
        r = client.request(method, "/mcp", headers=headers,
                           json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"} if method == "POST" else None)
        assert r.status_code == 401, (method, r.text)
        assert r.headers["www-authenticate"].startswith("Bearer")
        assert KEY not in r.text


def test_tc_key_003_the_web_app_stays_open_and_apart(client):
    """No key in the browser, and its files are not those of the people who use /mcp."""
    assert client.get("/").status_code == 200
    file = upload(client, pdf(), **WEB)
    r = _call(client, KEY, "inspect_document", {"file_id": file["file_id"]})
    assert r.json()["result"]["isError"] is True


def test_tc_key_004_files_stored_before_the_key_was_set_can_still_be_used(client):
    stored = get_runtime().store.put_bytes(ANONYMOUS_OWNER, pdf(3), name="a.pdf", mime="application/pdf")
    r = _call(client, KEY, "inspect_document", {"file_id": stored.file_id})
    assert not r.json()["result"].get("isError"), r.text


def test_tc_key_005_no_sign_in_server_is_advertised(client):
    """A client that met the 401 must not be sent to an OAuth server that does not exist."""
    for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp",
                 "/.well-known/oauth-authorization-server"):
        assert client.get(path).status_code == 404
    assert "resource_metadata" not in client.post("/mcp", json={}).headers["www-authenticate"]


def test_tc_key_006_mcp_answers_at_any_name_and_the_open_web_app_does_not(client):
    """The key does what the host check is for; the web app has no key and keeps the check."""
    client.headers["Host"] = "proxy.example"
    assert _rpc(client, KEY, "tools/list").status_code == 200
    assert client.get("/api/web/tools").status_code == 421


@pytest.mark.parametrize("key", ["", "   "])
def test_tc_key_007_an_empty_key_changes_nothing(monkeypatch, tmp_path, key):
    with TestClient(open_app(monkeypatch, tmp_path, mcp_key=key), base_url=BASE_URL) as c:
        assert _names(c, "whatever") == SNAPSHOT_NAMES


@pytest.mark.parametrize("key", ["short", "x" * 15, "with a space inside it", "naïve-key-0123456789", 'quote"0123456789abcd'])
def test_tc_key_008_a_weak_or_unsendable_key_stops_the_start_and_is_not_printed(monkeypatch, tmp_path, key):
    with pytest.raises(RuntimeError, match="MORPHYARD_MCP_KEY must have at least 16") as e:
        open_app(monkeypatch, tmp_path, mcp_key=key)
    assert key not in str(e.value)


def test_tc_key_009_a_key_with_mcp_gate_on_stops_the_start(monkeypatch, tmp_path):
    """Two ways to sign in, of which one would be ignored without a word."""
    from src.auth import build_auth_provider
    from types import SimpleNamespace
    config = SimpleNamespace(auth=AuthConfig(enabled=True, issuer="http://gate.test", mcp_key=KEY))
    with pytest.raises(RuntimeError, match="Set AUTH_ENABLED=false") as e:
        build_auth_provider(config, env_refs={"auth.mcp_key": "MORPHYARD_MCP_KEY"})
    assert KEY not in str(e.value)


def test_tc_key_010_a_key_written_into_the_config_file_is_refused():
    from src.auth import build_auth_provider
    from types import SimpleNamespace
    config = SimpleNamespace(auth=AuthConfig(enabled=False, mcp_key=KEY))
    with pytest.raises(RuntimeError, match="reference") as e:
        build_auth_provider(config, env_refs={})
    assert KEY not in str(e.value) and KEY not in repr(config.auth)


def test_tc_key_011_the_variable_reaches_the_setting(monkeypatch):
    """Through the config.yaml that ships."""
    monkeypatch.setenv("MORPHYARD_MCP_KEY", KEY)
    monkeypatch.setattr(Config, "_config_model", None)
    for name in ("_config", "_module_configs", "_env_refs"):
        monkeypatch.setattr(Config, name, {})
    Config.set_config("config/config.yaml")
    model: ConfigModel = Config.get_config_model()
    assert model.auth.mcp_key == KEY and "auth.mcp_key" in Config.get_env_refs()


def test_tc_key_012_the_log_says_what_is_open_and_never_the_key(monkeypatch, tmp_path, caplog_loguru):
    with TestClient(open_app(monkeypatch, tmp_path, mcp_key=KEY), base_url=BASE_URL) as c:
        _names(c, KEY)
        c.post("/mcp", headers={"Authorization": f"Bearer {KEY}x"}, json={})
    assert any("protects /mcp only" in m for m in caplog_loguru)
    assert not any("Authentication is DISABLED" in m for m in caplog_loguru)
    assert not any(KEY in m for m in caplog_loguru)
