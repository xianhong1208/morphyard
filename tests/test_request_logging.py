"""What a tool call leaves in the logs: enough to follow it, never the document or a secret."""

import base64
import io

import pytest
from pypdf import PdfWriter
from starlette.testclient import TestClient

from app import create_app
from src.config.config_manager import Config
from src.config.model import (
    AuthConfig,
    ConfigModel,
    FilesConfig,
    LoggingConfig,
    McpToolsConfig,
    ModuleConfig,
    ModulesConfig,
    ServerConfig,
)
from src.middleware.request_logging import describe_args

PASSWORD = "open-sesame-4711"
WATERMARK = "Confidential for Alice"


def _pdf() -> str:
    writer = PdfWriter()
    writer.add_blank_page(200, 300)
    out = io.BytesIO()
    writer.write(out)
    return base64.b64encode(out.getvalue()).decode()


@pytest.fixture
def call_tool(tmp_path, monkeypatch):
    """Call a tool over HTTP on the whole app, as a client does; returns the reply's text."""
    module = ModuleConfig(mcp_tools=McpToolsConfig(
        module="src.fastmcp_tools.morphyard_tools", function_name="register_morphyard_tools"))
    monkeypatch.setattr(Config, "get_module_model", staticmethod(lambda name: module))
    config = ConfigModel(
        server=ServerConfig(host="127.0.0.1", port=5061), auth=AuthConfig(enabled=False),
        logging=LoggingConfig(level="DEBUG"), files=FilesConfig(data_dir=str(tmp_path / "data")),
        modules=ModulesConfig(enabled=["morphyard"]),
    )
    headers = {"Accept": "application/json, text/event-stream"}
    with TestClient(create_app(config, transport="http"),
                    base_url="http://127.0.0.1:5061") as client:
        started = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"}}})
        headers["mcp-session-id"] = started.headers["mcp-session-id"]
        client.post("/mcp", headers=headers,
                    json={"jsonrpc": "2.0", "method": "notifications/initialized"})

        def call(tool, **arguments):
            reply = client.post("/mcp", headers=headers, json={
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": tool, "arguments": arguments}})
            assert reply.status_code == 200
            return reply.text

        yield call


def test_call_is_logged_without_file_or_password(call_tool, caplog_loguru):
    """TC-RLOG-001: a call's log names the tool, the file and its size, not its bytes or password."""
    pdf = _pdf()
    reply = call_tool("pdf_protect", password=PASSWORD, file_content=pdf, file_name="plan.pdf")
    logged = "\n".join(caplog_loguru)
    assert "plan_protected.pdf" in reply
    assert PASSWORD not in logged and pdf[:60] not in logged
    assert "tool=pdf_protect" in logged and "plan.pdf" in logged and f"<{len(pdf)} chars>" in logged


def test_pipeline_step_arguments_are_covered(call_tool, caplog_loguru):
    """TC-RLOG-002: passwords and text inside pipeline steps stay out too; the tools are named."""
    reply = call_tool("pipeline", file_content=_pdf(), file_name="plan.pdf", steps=[
        {"tool": "pdf_watermark", "args": {"text": WATERMARK, "position": "center"}},
        {"tool": "pdf_protect", "args": {"password": PASSWORD}}])
    logged = "\n".join(caplog_loguru)
    assert "sig=" in reply, reply
    assert PASSWORD not in logged and WATERMARK not in logged
    assert "pdf_watermark" in logged and "center" in logged


def test_reply_is_not_logged(call_tool, caplog_loguru):
    """TC-RLOG-003: the reply's signed link and document text stay out of the logs; its status is in."""
    link = call_tool("pdf_rotate", degrees=90, file_content=_pdf(), file_name="plan.pdf")
    text = call_tool("extract_text", file_name="notes.md", mime_type="text/markdown",
                     file_content=base64.b64encode(b"# Salaries of the board").decode())
    logged = "\n".join(caplog_loguru)
    assert "sig=" in link and "Salaries of the board" in text
    assert "sig=" not in logged and "Salaries" not in logged
    assert "tool=pdf_rotate -> 200" in logged


@pytest.mark.parametrize(("args", "shown"), [
    ({"added_later": "private text"}, {"added_later": "<12 chars>"}),
    ({"password": 4711, "owner_password": "x"}, {"password": "***", "owner_password": "***"}),
    ({"file_name": "A" * 5000}, {"file_name": "<5000 chars>"}),
    ({"file_id": "f_o2UZabcdefgh"}, {"file_id": "f_o2UZab…"}),
    ({"degrees": 90, "allow_print": False, "pages": None},
     {"degrees": 90, "allow_print": False, "pages": None}),
    ("not an object", "<13 chars>"),
])
def test_only_listed_text_is_shown(args, shown):
    """TC-RLOG-004: text is shown only for listed arguments of a normal length; numbers,
    switches and shortened ids stay readable."""
    assert describe_args(args) == shown
