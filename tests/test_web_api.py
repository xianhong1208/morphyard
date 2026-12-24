"""The web app's API (/api/web): tools, upload, run, download, and who may do what.

The real app with real tools and real tokens; only MCP Gate's side of the policy feed is faked
(the harness of test_tool_policy.py).
"""

from __future__ import annotations

import io
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from pypdf import PdfReader, PdfWriter
from starlette.testclient import TestClient
from test_tool_policy import (  # noqa: F401 - fixtures
    BASE_URL,
    FakeGate,
    _build_app,
    _call,
    _error_text,
    _hashes,
    _no_tool_policy_left_over,
    _quota,
    _token,
    rsa_key,
)

from src.auth import tool_policy as tpm
from src.domain.convert import registry, service
from src.domain.jobs import get_jobs
from src.domain.operations import OpResult, list_operations

WEB = {"X-Morphyard-Web": "1"}
FILE_TOOLS = {op.name for op in list_operations()} - {"list_supported_conversions"}


def pdf(pages=1) -> bytes:
    writer, out = PdfWriter(), io.BytesIO()
    for n in range(pages):
        writer.add_blank_page(200 + n, 300)
    writer.write(out)
    return out.getvalue()


def open_app(monkeypatch, data_dir, mcp_key=None, **web):
    """The app with authentication off, or with a fixed key for /mcp."""
    import app as app_module
    from src.config.config_manager import Config
    from src.config.model import (AppConfig, AuthConfig, ConfigModel, FilesConfig, LoggingConfig,
                                  ModulesConfig, ServerConfig, WebConfig)
    module = SimpleNamespace(mcp_tools=SimpleNamespace(
        module="src.fastmcp_tools.morphyard_tools", function_name="register_morphyard_tools"))
    monkeypatch.setattr(Config, "get_module_model", staticmethod(lambda name: module))
    monkeypatch.setattr(Config, "_env_refs", {"auth.mcp_key": "MORPHYARD_MCP_KEY"} if mcp_key else {})
    return app_module.create_app(ConfigModel(
        server=ServerConfig(host="127.0.0.1", port=5050, transport="http"),
        auth=AuthConfig(enabled=False, base_url=BASE_URL, mcp_key=mcp_key), logging=LoggingConfig(level="WARNING"),
        app=AppConfig(name="Morphyard", version="1", title="Morphyard", description=""),
        modules=ModulesConfig(enabled=["morphyard"]), files=FilesConfig(data_dir=str(data_dir)),
        web=WebConfig(**web)), transport="http")


@pytest.fixture
def browser(monkeypatch, tmp_path):
    with TestClient(open_app(monkeypatch, tmp_path), base_url=BASE_URL, headers=WEB) as c:
        yield c


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def upload(c, data, name="a.pdf", **headers):
    r = c.post("/api/web/files", content=data, headers={"X-File-Name": quote(name), **headers})
    assert r.status_code == 201, r.text
    return r.json()


def start(c, tool, files, options=None, **headers):
    return c.post("/api/web/jobs", headers=headers,
                  json={"tool": tool, "options": options or {}, "files": files})


def finish(c, r, **headers):
    assert r.status_code == 202, r.text
    for _ in range(10):
        job = c.get(f"/api/web/jobs/{r.json()['job_id']}?wait=20", headers=headers).json()
        if job["status"] not in ("queued", "running"):
            return job
    raise AssertionError(job)


def error(r):
    return r.status_code, r.json()["error"]


# -- without sign-in --------------------------------------------------------------------------------


def test_tools_lists_every_file_tool_with_its_options_and_limits(browser):
    """TC-WEB-001: the 18 file tools (not list_supported_conversions, which takes no file) with their
    options, formats and file counts; the limits; nothing cached."""
    r = browser.get("/api/web/tools")
    body = r.json()
    tools = {t["name"]: t for t in body["tools"]}
    assert set(tools) == FILE_TOOLS and len(tools) == 19
    assert (tools["pdf_merge"]["min_files"], tools["pdf_merge"]["max_files"]) == (2, 20)
    assert (tools["pdf_rotate"]["min_files"], tools["pdf_rotate"]["max_files"]) == (1, 1)
    assert tools["pdf_rotate"]["input_formats"] == ["pdf"]
    assert "degrees" in tools["pdf_rotate"]["options"]["properties"]
    assert all(t["needs_scope"] is None for t in tools.values())
    assert body["limits"]["max_file_mb"] == service.MAX_INPUT_MB and body["limits"]["keep_sec"] == 3600
    assert r.headers["cache-control"] == "no-store"


def test_conversions_are_what_convert_document_can_plan(monkeypatch):
    """TC-WEB-002: the listed targets are exactly the pairs the planner accepts, multi-hop included
    (over the whole route table, whichever engines this machine has)."""
    monkeypatch.setattr(registry, "_is_usable", lambda route: True)
    listed = registry.conversion_targets()
    assert "docx" in listed["md"] and "pdf" in listed["md"]
    for src in ("md", "pdf", "png", "xlsx"):
        planned = set()
        for dst in {r.dst for r in registry.DIRECT_ROUTES.values()} - {src}:
            try:
                registry.plan_conversion(src, dst, prefer_fidelity=False)
                planned.add(dst)
            except registry.NoConversionPathError:
                pass
        assert set(listed.get(src, [])) == planned, src


def test_upload_run_download_and_go_on_with_the_result(browser):
    """TC-WEB-003: upload two PDFs, merge them, rotate the result by its file_id, download it."""
    a, b = upload(browser, pdf(1), "a.pdf"), upload(browser, pdf(2), "報告 b.pdf")
    assert (b["name"], b["format"], b["size"]) == ("報告 b.pdf", "pdf", len(pdf(2)))
    merged = finish(browser, start(browser, "pdf_merge", [a["file_id"], b["file_id"]]))
    assert merged["status"] == "completed", merged
    [result] = merged["result"]["files"]
    assert result["format"] == "pdf" and result["name"].endswith(".pdf")
    rotated = finish(browser, start(browser, "pdf_rotate", [result["file_id"]], {"degrees": 90}))
    [last] = rotated["result"]["files"]
    r = browser.get(last["download"])
    pages = PdfReader(io.BytesIO(r.content)).pages
    assert len(pages) == 3 and all(p.rotation == 90 for p in pages)
    assert r.headers["content-disposition"].startswith("attachment;")
    assert r.headers["content-security-policy"] == "sandbox"


def test_a_report_tool_answers_with_its_report(browser):
    """TC-WEB-004: a tool that makes no file returns its report."""
    f = upload(browser, pdf(3))
    job = finish(browser, start(browser, "inspect_document", [f["file_id"]]))
    assert job["result"]["report"]["page_count"] == 3 and job["result"]["files"] == []


def test_another_browser_sees_none_of_it(monkeypatch, tmp_path):
    """TC-WEB-005: without sign-in each browser gets its own HttpOnly, SameSite=Strict id; another
    browser can neither download, use nor look up what the first one made."""
    app = open_app(monkeypatch, tmp_path)
    with TestClient(app, base_url=BASE_URL, headers=WEB) as one:
        r = one.get("/api/web/tools")
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        assert "set-cookie" not in one.get("/api/web/tools").headers
        f = upload(one, pdf())
        started = start(one, "pdf_rotate", [f["file_id"]], {"degrees": 90})
        assert finish(one, started)["status"] == "completed"
        path = f"/api/web/jobs/{started.json()['job_id']}"
        mine = dict(one.cookies)
        one.cookies.clear()
        assert error(one.get(f["download"])) == (404, "file_not_found")
        assert error(start(one, "pdf_rotate", [f["file_id"]], {"degrees": 90})) == (404, "file_not_found")
        assert error(one.get(path)) == (404, "job_not_found")
        assert error(one.delete(path)) == (404, "job_not_found")
        one.cookies.clear()
        one.cookies.update(mine)
        assert one.get(f["download"]).content == pdf()


def test_a_forged_browser_id_is_replaced(browser):
    """TC-WEB-006: a cookie that is not an id this server makes is not taken as one."""
    r = browser.get("/api/web/tools", headers={"Cookie": "morphyard_browser=x"})
    assert "morphyard_browser=" in r.headers["set-cookie"]


@pytest.mark.parametrize("method, path", [("POST", "/files"), ("POST", "/jobs"), ("DELETE", "/jobs/j_x")])
def test_a_request_another_site_could_send_is_refused(browser, method, path):
    """TC-WEB-007: a change without the X-Morphyard-Web header is refused, and no CORS preflight
    allows another site to send it."""
    r = browser.request(method, "/api/web" + path, headers={"X-Morphyard-Web": ""}, content=b"{}")
    assert error(r) == (403, "web_header_required")
    r = browser.options("/api/web" + path, headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "x-morphyard-web"})
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("tool, count, options, expected", [
    ("no_such_tool", 1, {}, (404, "tool_not_available")),
    ("list_supported_conversions", 1, {}, (404, "tool_not_available")),
    ("pipeline", 1, {}, (404, "tool_not_available")),
    ("pdf_merge", 1, {}, (422, "wrong_file_count")),
    ("pdf_rotate", 2, {"degrees": 90}, (422, "wrong_file_count")),
    ("pdf_rotate", 0, {"degrees": 90}, (422, "wrong_file_count")),
    ("pdf_rotate", 1, {}, (422, "invalid_options")),
    ("pdf_rotate", 1, {"degrees": 90, "extra": 1}, (422, "invalid_options")),
])
def test_a_bad_run_is_refused_and_leaves_no_job(browser, tool, count, options, expected):
    """TC-WEB-008: a run that cannot start is refused at once with a code, and is not kept as a job."""
    f = upload(browser, pdf())
    assert error(start(browser, tool, [f["file_id"]] * count, options)) == expected
    assert get_jobs().status()["kept"] == 0 and get_jobs().status()["active"] == 0


def test_a_refused_password_is_neither_answered_nor_logged(browser, caplog_loguru):
    """TC-WEB-009: refusals name the option, never its value."""
    f = upload(browser, pdf())
    wrong = start(browser, "pdf_unlock", [f["file_id"]], {"password": ["hunter2-secret"]})
    assert wrong.json()["details"]["problems"][0]["option"] == "password"
    malformed = browser.post("/api/web/jobs", content=b'{"tool": 5, "options": {"password": "hunter2-secret"}}')
    assert error(malformed) == (400, "invalid_request")
    assert "hunter2-secret" not in wrong.text + malformed.text + "".join(caplog_loguru)


def test_a_run_that_fails_says_why(browser):
    """TC-WEB-010: a run the tool declines ends as failed with a code and the tool's message."""
    f = upload(browser, b"# hello", "a.md")
    assert f["format"] == "md"
    job = finish(browser, start(browser, "pdf_rotate", [f["file_id"]], {"degrees": 90}))
    assert job["status"] == "failed" and job["error"]["code"] == "operation_refused"
    assert "PDF" in job["error"]["message"] and "result" not in job


def test_an_unexpected_failure_does_not_show_its_text(browser, monkeypatch):
    """TC-WEB-011: an error that is not one of Morphyard's is answered in general terms."""
    from src.api.web import runs

    async def broken(*args, **kwargs):
        raise RuntimeError("/secret/path exploded")
    monkeypatch.setattr(runs, "execute", broken)
    f = upload(browser, pdf())
    r = start(browser, "pdf_rotate", [f["file_id"]], {"degrees": 90})
    job = finish(browser, r)
    assert job["error"]["code"] == "internal_error" and "/secret" not in str(job["error"])


def test_uploads_over_the_limit_or_empty_are_refused(browser, monkeypatch):
    """TC-WEB-012: the size limit holds for a declared size and for a chunked body; nothing is kept."""
    monkeypatch.setattr(service, "MAX_INPUT_MB", 1)
    big = b"x" * (1024 * 1024 + 1)
    assert error(browser.post("/api/web/files", content=big)) == (413, "too_large")
    assert error(browser.post("/api/web/files", content=iter([big]))) == (413, "too_large")
    assert error(browser.post("/api/web/files", content=b"")) == (400, "empty")
    assert browser.get("/health").json()["store"]["files"] == 0


def test_a_run_request_over_the_limit_is_refused(browser, monkeypatch):
    """TC-WEB-013: the body of a run request is capped."""
    from src.api.router import web
    monkeypatch.setattr(web, "MAX_RUN_BODY", 100)
    assert error(start(browser, "pdf_rotate", ["f" * 200])) == (413, "request_too_large")


def test_a_run_can_be_stopped(browser, monkeypatch):
    """TC-WEB-014: DELETE stops a running job; the per-person limit answers 429 meanwhile."""
    import asyncio

    from src.api.web import runs
    stopped = []

    async def slow(*args, **kwargs):
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            stopped.append(True)
            raise
        return OpResult()
    monkeypatch.setattr(runs, "execute", slow)
    f = upload(browser, pdf())
    ids = [start(browser, "pdf_rotate", [f["file_id"]], {"degrees": 90}).json()["job_id"] for _ in range(5)]
    assert browser.get(f"/api/web/jobs/{ids[0]}").json()["status"] == "running"
    assert error(start(browser, "pdf_rotate", [f["file_id"]], {"degrees": 90})) == (429, "too_many_jobs")
    for job_id in ids:
        assert browser.delete(f"/api/web/jobs/{job_id}").json()["status"] == "cancelled"
    assert len(stopped) == 5


def test_web_off_answers_nothing(monkeypatch, tmp_path):
    """TC-WEB-015: MORPHYARD_WEB_ENABLED=false: the endpoints do not exist; it ships on."""
    import pathlib

    import yaml
    raw = yaml.safe_load((pathlib.Path(__file__).parent.parent / "config" / "config.yaml").read_text("utf-8"))
    assert raw["web"]["enabled"] == "${MORPHYARD_WEB_ENABLED:-true}"
    with TestClient(open_app(monkeypatch, tmp_path, enabled=False), base_url=BASE_URL, headers=WEB) as c:
        assert c.get("/api/web/tools").status_code == 404
        assert c.post("/api/web/files", content=pdf()).status_code == 404
        assert c.get("/health").status_code == 200


# -- with MCP Gate tokens ---------------------------------------------------------------------------


def test_with_auth_on_every_endpoint_needs_a_valid_token(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WEB-016: no token, a broken one or one signed by someone else gets 401 on every endpoint,
    and the browser cookie of the sign-in-free mode opens nothing."""
    from cryptography.hazmat.primitives.asymmetric import rsa
    app = _build_app(monkeypatch, rsa_key, FakeGate(), tmp_path, enabled=False)
    other = _token(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    with TestClient(app, base_url=BASE_URL, headers=WEB) as c:
        for headers in ({}, bearer("nonsense"), bearer(other), {"Cookie": "morphyard_browser=" + "a" * 43}):
            for method, path in (("GET", "/tools"), ("POST", "/files"), ("GET", "/files/f_x/content"),
                                 ("POST", "/jobs"), ("GET", "/jobs/j_x"), ("DELETE", "/jobs/j_x")):
                r = c.request(method, "/api/web" + path, headers=headers)
                assert error(r) == (401, "sign_in_required"), (method, path)
                assert r.headers["www-authenticate"] == "Bearer" and "set-cookie" not in r.headers


def test_with_auth_on_a_required_scope_is_required_here_too(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WEB-017: a token without a scope of auth.required_scopes is refused by the web API with the
    same status as by /mcp; with the scope both work."""
    from src.auth import fastmcp_verifier
    real = fastmcp_verifier.RevocationAwareJWTVerifier
    monkeypatch.setattr(fastmcp_verifier, "RevocationAwareJWTVerifier",
                        lambda **kw: real(**kw, required_scopes=["morphyard:use"]))
    app = _build_app(monkeypatch, rsa_key, FakeGate(), tmp_path, enabled=False)
    with TestClient(app, base_url=BASE_URL) as c:
        plain, scoped = _token(rsa_key), _token(rsa_key, scope="mcp:tools morphyard:use")
        assert error(c.get("/api/web/tools", headers=bearer(plain))) == (401, "sign_in_required")
        assert _call(c, plain, "list_supported_conversions").status_code == 401
        assert c.get("/api/web/tools", headers=bearer(scoped)).status_code == 200
        assert _call(c, scoped, "list_supported_conversions").status_code == 200


def test_a_person_has_the_same_files_and_jobs_on_the_web_and_over_mcp(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WEB-018: the owner is the token's sub: a web upload works in an MCP call, a web job shows
    in job_status, and another person gets neither."""
    app = _build_app(monkeypatch, rsa_key, FakeGate(), tmp_path, enabled=False)
    alice, bob = _token(rsa_key, sub="alice"), _token(rsa_key, sub="bob")
    with TestClient(app, base_url=BASE_URL) as c:
        f = upload(c, pdf(2), **bearer(alice))
        seen = _call(c, alice, "inspect_document", {"file_id": f["file_id"]}).json()["result"]
        assert seen["structuredContent"]["page_count"] == 2
        assert error(c.get(f["download"], headers=bearer(bob))) == (404, "file_not_found")
        for tool in ("pdf_rotate", "inspect_document"):
            r = start(c, tool, [f["file_id"]], {"degrees": 90} if tool == "pdf_rotate" else {}, **bearer(alice))
            finish(c, r, **bearer(alice))
            job_id = r.json()["job_id"]
            status = _call(c, alice, "job_status", {"job_id": job_id}).json()["result"]
            assert not status.get("isError") and ("page_count" in str(status) or "file_id" in str(status))
            assert error(c.get(f"/api/web/jobs/{job_id}", headers=bearer(bob))) == (404, "job_not_found")


def test_approvals_rules_and_scopes_apply_to_web_runs(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WEB-019: an unapproved tool and one denied by a rule are neither listed nor run, and look
    like a tool that does not exist; one that needs a scope is listed as such and refused."""
    gate = FakeGate()
    app = _build_app(monkeypatch, rsa_key, gate, tmp_path)
    gate.approved = {h for n, h in _hashes().items() if n != "pdf_watermark"}
    gate.quotas = []
    gate.policy(rules=[{"id": "r1", "effect": "deny", "subject": {"kind": "user", "id": "alice"},
                        "tools": ["pdf_rotate"], "expires_at": None}],
                tool_scopes={"pdf_compress": {"any_of": ["morphyard:write"], "challenge": "morphyard:write"}})
    with TestClient(app, base_url=BASE_URL) as c:
        alice, bob = bearer(_token(rsa_key, sub="alice")), bearer(_token(rsa_key, sub="bob", jti="j-2"))
        tools = {t["name"]: t for t in c.get("/api/web/tools", headers=alice).json()["tools"]}
        assert set(tools) == FILE_TOOLS - {"pdf_watermark", "pdf_rotate"}
        assert tools["pdf_compress"]["needs_scope"] == "morphyard:write"
        assert tools["pdf_split"]["needs_scope"] is None
        f = upload(c, pdf(), **alice)["file_id"]
        unknown = start(c, "no_such_tool", [f], **alice)
        for tool in ("pdf_rotate", "pdf_watermark"):
            # Bad options on purpose: the policy answers before the options are looked at.
            assert error(start(c, tool, [f], **alice)) == error(unknown) == (404, "tool_not_available")
        assert error(start(c, "pdf_compress", [f], **alice)) == (403, "tool_needs_scope")
        assert get_jobs().status()["kept"] == 0
        g = upload(c, pdf(), **bob)["file_id"]
        assert finish(c, start(c, "pdf_rotate", [g], {"degrees": 90}, **bob), **bob)["status"] == "completed"
        c.portal.call(tpm.get_tool_policy().audit.flush)
    assert [(x["tool"], x["outcome"], x.get("reason")) for x in gate.calls] == [
        ("pdf_rotate", "denied", "denied_by_rule"), ("pdf_watermark", "denied", "not_approved"),
        ("pdf_compress", "denied", "missing_scope"), ("pdf_rotate", "ok", None)]


def test_web_runs_and_mcp_calls_share_one_quota(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WEB-020: a quota of 2 a minute is used up by one web run and one MCP call, whichever way the
    third comes; a run refused for bad options counts, as over MCP, and is reported so."""
    gate = FakeGate()
    app = _build_app(monkeypatch, rsa_key, gate, tmp_path)
    gate.approved = set(_hashes().values())
    gate.quotas = [_quota("pdf_rotate", per_minute=2), _quota("pdf_split", per_minute=1)]
    with TestClient(app, base_url=BASE_URL) as c:
        token = _token(rsa_key)
        alice = bearer(token)
        f = upload(c, pdf(), **alice)["file_id"]
        finish(c, start(c, "pdf_rotate", [f], {"degrees": 90}, **alice), **alice)
        assert not _call(c, token, "pdf_rotate", {"file_id": f, "degrees": 90}).json()["result"].get("isError")
        assert error(start(c, "pdf_rotate", [f], {"degrees": 90}, **alice)) == (429, "quota_exceeded")
        assert "pdf_rotate" in _error_text(_call(c, token, "pdf_rotate", {"file_id": f, "degrees": 90}))
        assert error(start(c, "pdf_split", [f], {"pages_per_file": "x"}, **alice)) == (422, "invalid_options")
        assert error(start(c, "pdf_split", [f], **alice)) == (429, "quota_exceeded")
        c.portal.call(tpm.get_tool_policy().audit.flush)
    assert [(x["tool"], x["outcome"]) for x in gate.calls] == [
        ("pdf_rotate", "ok"), ("pdf_rotate", "ok"), ("pdf_rotate", "denied"), ("pdf_rotate", "denied"),
        ("pdf_split", "invalid_arguments"), ("pdf_split", "denied")]


def test_a_web_run_is_reported_with_its_own_duration_and_outcome(monkeypatch, rsa_key, tmp_path):  # noqa: F811
    """TC-WEB-021: the report covers the whole run, not only its start, and a failed run is an error;
    it carries no file name."""
    import asyncio

    from src.api.web import runs
    gate = FakeGate()
    app = _build_app(monkeypatch, rsa_key, gate, tmp_path)
    gate.approved = set(_hashes().values())
    gate.quotas = []
    real = runs.execute

    async def slower(*args, **kwargs):
        await asyncio.sleep(0.2)
        return await real(*args, **kwargs)
    monkeypatch.setattr(runs, "execute", slower)
    with TestClient(app, base_url=BASE_URL) as c:
        alice = bearer(_token(rsa_key))
        good = upload(c, pdf(), "private-name.pdf", **alice)["file_id"]
        bad = upload(c, b"# text", "private-name.md", **alice)["file_id"]
        for f in (good, bad):
            finish(c, start(c, "pdf_rotate", [f], {"degrees": 90}, **alice), **alice)
        c.portal.call(tpm.get_tool_policy().audit.flush)
    assert [x["outcome"] for x in gate.calls] == ["ok", "error"]
    assert all(x["duration_ms"] >= 190 for x in gate.calls)
    assert "private-name" not in str(gate.calls)
