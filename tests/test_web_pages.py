"""The web app's pages: which addresses serve them, their headers, and that the pages have words
for everything the server can answer."""

from __future__ import annotations

import ast
import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image
from starlette.testclient import TestClient
from test_web_api import (  # noqa: F401 - fixtures
    BASE_URL,
    browser,
    finish,
    open_app,
    pdf,
    start,
    upload,
)

from src.domain.exceptions import _HTTP_STATUS_BY_ERROR_CODE
from src.domain.operations import convert_ops
from src.domain.operations.convert_ops import FIDELITY_LOSSY

ROOT = Path(__file__).resolve().parents[1]
LOCALES = {p.stem: json.loads(p.read_text("utf-8")) for p in (ROOT / "frontend/src/locales").glob("*.json")}


@pytest.mark.parametrize("path", ["/", "/tools/merge", "/tools/no-such-tool"])
def test_tc_wpg_001_every_page_address_serves_the_app(browser, path):  # noqa: F811
    r = browser.get(path)
    assert r.status_code == 200 and '<div id="root">' in r.text
    assert r.headers["cache-control"] == "no-cache"
    policy = r.headers["content-security-policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy
    assert browser.head(path).status_code == 200


def test_tc_wpg_002_the_page_s_files_are_served_and_may_be_cached(browser):  # noqa: F811
    found = re.findall(r'(?:src|href)="(/assets/[^"]+)"', browser.get("/").text)
    assert len(found) >= 3  # script, style, icon
    for path in found:
        r = browser.get(path)
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
        assert r.headers["x-content-type-options"] == "nosniff"
    assert browser.get("/assets/gone.js").status_code == 404
    assert "SIL OPEN FONT LICENSE" in browser.get("/licences.txt").text


def test_tc_wpg_003_nothing_on_the_page_comes_from_another_server(browser):  # noqa: F811
    style = next(p for p in re.findall(r'href="(/assets/[^"]+\.css)"', browser.get("/").text))
    for text in (browser.get("/").text, browser.get(style).text):
        assert not re.search(r"(?:https?:)?//[\w-]+\.\w+", text)


def test_tc_wpg_004_with_the_web_app_off_the_service_page_is_back_at_the_root(monkeypatch, tmp_path):
    with TestClient(open_app(monkeypatch, tmp_path, enabled=False), base_url=BASE_URL) as c:
        assert 'href="/docs"' in c.get("/").text
        assert c.get("/tools/merge").status_code == 404
        assert 'href="/docs"' in c.get("/about").text


def _codes_in_source() -> set[str]:
    """Every literal error code: `error_code="..."` (given or as a default), `SomeError(text, "...")`
    and `{"error": "..."}`."""
    found = set()
    for path in (ROOT / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            values = []
            if isinstance(node, ast.Call):
                values = [k.value for k in node.keywords if k.arg == "error_code"]
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if (name.endswith(("Error", "Exception", "__init__"))
                        and name != "ConversionFailedError"):  # its second argument is a format
                    values += node.args[1:2]
            elif isinstance(node, ast.arguments):
                values = [d for a, d in zip(reversed(node.args), reversed(node.defaults))
                          if a.arg == "error_code"]
            elif isinstance(node, ast.Dict):
                values = [v for k, v in zip(node.keys, node.values)
                          if isinstance(k, ast.Constant) and k.value == "error"]
            found |= {v.value.lower() for v in values
                      if isinstance(v, ast.Constant) and isinstance(v.value, str)
                      and re.fullmatch(r"[A-Za-z_]+", v.value)}
    return found


# The web app takes no URLs and has no pipeline, uses no signed links, and MCP Gate's
# "insufficient_scope" reaches it as tool_needs_scope.
NOT_ON_THE_WEB = {"url_refused", "url_fetch_failed", "url_too_large", "pipeline_invalid",
                  "pipeline_step_failed", "not_found", "insufficient_scope"}
# What a failed sign-in brings back in the address (src/api/router/web_session.py).
SIGN_IN_ERRORS = {"sign_in_denied", "sign_in_expired", "sign_in_failed", "mcp_gate_sign_in_unavailable"}


@pytest.mark.parametrize("language", sorted(LOCALES))
def test_tc_wpg_005_the_page_has_words_for_every_error(language):
    codes = _codes_in_source() | set(_HTTP_STATUS_BY_ERROR_CODE) | SIGN_IN_ERRORS
    assert {"operation_refused", "client_not_approved", "storage_full", "pdf_password_required",
            "pdf_invalid_request"} <= codes
    assert codes - NOT_ON_THE_WEB - set(LOCALES[language]["errors"]) == set()


class _Route:
    def __init__(self, fidelity):
        self.fidelity = fidelity


@pytest.mark.parametrize("plan, code", [
    ([], None),
    ([_Route("high")], None),
    ([_Route("high"), _Route("high")], "intermediate_format"),
    ([_Route("high"), _Route(FIDELITY_LOSSY)], "layout_reflowed"),
])
def test_tc_wpg_006_a_conversion_that_changes_the_look_says_so_in_both_places(plan, code):
    assert convert_ops.fidelity_notice(plan) == code
    assert bool(convert_ops.fidelity_warning(plan)) == (code is not None)
    if code:
        assert all(words["notices"][code] for words in LOCALES.values())


def test_tc_wpg_007_the_web_result_carries_the_notices(browser):  # noqa: F811
    small = upload(browser, pdf())
    done = finish(browser, start(browser, "pdf_compress", [small["file_id"]]))
    assert done["result"]["notices"] == ["already_small"]
    assert all(words["notices"]["already_small"] for words in LOCALES.values())
    merged = finish(browser, start(browser, "pdf_merge", [small["file_id"]] * 2))
    assert merged["result"]["notices"] == []


def _image(fmt: str, **options) -> bytes:
    out = io.BytesIO()
    Image.effect_noise((900, 900), 90).convert("RGB").save(out, fmt, **options)
    return out.getvalue()


def test_tc_wpg_008_a_pdf_that_did_shrink_has_no_notice(browser):  # noqa: F811
    big = upload(browser, _image("PDF", resolution=600, quality=100))
    done = finish(browser, start(browser, "pdf_compress", [big["file_id"]]))
    assert done["result"]["files"][0]["size"] < big["size"]
    assert done["result"]["notices"] == []


def test_tc_wpg_009_a_conversion_passes_its_notice_on(browser, monkeypatch):  # noqa: F811
    # png -> bmp needs no engine outside Python; the notice itself is TC-WPG-006.
    options = {"target_format": "bmp", "output_name": "x"}
    png = upload(browser, _image("PNG"), "a.png")["file_id"]
    assert finish(browser, start(browser, "convert_document", [png], options))["result"]["notices"] == []
    monkeypatch.setattr(convert_ops, "fidelity_notice", lambda plan: "layout_reflowed")
    done = finish(browser, start(browser, "convert_document", [png], options))
    assert done["result"]["notices"] == ["layout_reflowed"]
