"""MCP protocol-level smoke test: receive file -> convert -> return file.

    # Start the server in another terminal, without authentication
    AUTH_ENABLED=false SERVER_PORT=5056 MORPHYARD_BASE_URL=http://127.0.0.1:5056 uv run python main.py
    # then
    uv run python scripts/mcp_smoke.py
    # (another server: MORPHYARD_SMOKE_URL=http://127.0.0.1:<port>/mcp)

Simulates a host that injects uploaded files, end to end:
  1. Connect to /mcp and list the tools (exactly what the AI sees)
  2. Call tools with base64 in file_content (playing the role of the host
     application's file-injection (artifact) mechanism)
  3. Inspect the returned content blocks: text summary + downloadable files

**Why pytest cannot replace this script.**
It caught a bug that is structurally invisible to unit tests: every tool returning a
list was missing `output_schema=None`, so the client received

    ToolError: Output validation error: outputSchema defined but no
    structured output returned

The tool functions themselves returned fine; FastMCP rejected the response only while
serializing it. It shows up only with a real MCP connection, a real tool call and a
real parse of the response.

It also pins down the real wire shape of File: it serializes as an EmbeddedResource
with the bytes in `block.resource.blob` (base64), not `block.data`.

When to run: after changing tool signatures or return shapes, after upgrading fastmcp,
and as post-deployment acceptance.

The sample document is deliberately Chinese so CJK fonts and text extraction get
exercised along the way.
"""
import asyncio
import base64
import os
import subprocess
import urllib.request
import tempfile
from pathlib import Path

from fastmcp import Client

URL = os.environ.get("MORPHYARD_SMOKE_URL", "http://127.0.0.1:5056/mcp")
WORK = Path(tempfile.mkdtemp(prefix="mcp_e2e_"))


def make_docx() -> bytes:
    """Build a Word file like one a user would upload."""
    md = """# 2026 年度供應商評估報告

## 評分結果

| 供應商 | 品質 | 交期 | 總分 |
|---|---|---|---|
| 甲公司 | 92 | 88 | 90 |
| 乙公司 | 85 | 95 | 90 |

## 結論

- 甲公司品質領先，建議續約
- 乙公司交期穩定，可作為第二來源
"""
    (WORK / "s.md").write_text(md, encoding="utf-8")
    subprocess.run(["pandoc", "-f", "markdown", "-t", "docx", "--standalone",
                    "-o", "report.docx", "s.md"], cwd=WORK, check=True)
    return (WORK / "report.docx").read_bytes()


def unwrap_file(block):
    """Extract (name, mime, bytes) from a content block; None if it is not a file.

    A FastMCP File serializes as an EmbeddedResource on the wire: the real bytes live
    in block.resource.blob (a base64 string), not block.data. Only ImageContent uses
    block.data. Both shapes must be handled.
    """
    resource = getattr(block, "resource", None)
    if resource is not None and getattr(resource, "blob", None):
        name = str(getattr(resource, "uri", "file")).rsplit("/", 1)[-1]
        return name, getattr(resource, "mimeType", "") or "", \
            base64.b64decode(resource.blob)
    data = getattr(block, "data", None)
    if data is not None:
        raw = base64.b64decode(data) if isinstance(data, str) else data
        return "inline", getattr(block, "mimeType", "") or "", raw
    return None


def describe(block) -> str:
    kind = type(block).__name__
    if getattr(block, "text", None):
        return f"[{kind}] {block.text[:200]}"
    if kind == "ResourceLink":
        return f"[{kind}] {block.name} mime={block.mime_type} {block.size}B {str(block.uri)[:60]}..."
    got = unwrap_file(block)
    if got:
        name, mime, raw = got
        return f"[{kind}] {name} mime={mime} {len(raw)}B head={raw[:6]!r}"
    return f"[{kind}] {block!r}"[:200]


def save_files(result, prefix: str) -> list:
    """Save every returned file block; returns a list of (path, bytes)."""
    saved = []
    for i, block in enumerate(result.content):
        got = unwrap_file(block)
        if not got:
            continue
        name, mime, raw = got
        ext = name.rsplit(".", 1)[-1] if "." in name else "bin"
        p = WORK / f"{prefix}_{i}.{ext}"
        p.write_bytes(raw)
        saved.append((p, raw))
    return saved


async def main():
    docx = make_docx()
    b64 = base64.b64encode(docx).decode()
    print(f"User uploads: report.docx ({len(docx)}B)\n")

    async with Client(URL) as client:
        tools = await client.list_tools()
        print(f"=== Tools visible to the AI ({len(tools)}) ===")
        for t in tools:
            first_line = (t.description or "").strip().split("\n")[0]
            print(f"  {t.name:<28} {first_line[:56]}")

        # -- Scenario 1: the user asks "what is this document about" --
        print("\n=== Scenario 1: 'what is this document about' -> extract_text ===")
        r = await client.call_tool("extract_text", {
            "file_content": b64, "file_name": "report.docx",
            "mime_type": "application/vnd.openxmlformats-officedocument"
                         ".wordprocessingml.document",
        })
        text = r.content[0].text
        print(text[:280])
        assert "供應商" in text and "甲公司" in text, "text extraction failed"

        # -- Scenario 2: the user says "convert it to PDF" --
        print("\n=== Scenario 2: 'convert it to PDF' -> convert_document ===")
        r = await client.call_tool("convert_document", {
            "target_format": "pdf", "output_name": "report",
            "file_content": b64, "file_name": "report.docx", "mime_type": None,
        })
        for b in r.content:
            print("  " + describe(b))
        files = save_files(r, "converted")
        assert files, "no file returned"
        pdf_path, pdf_bytes = files[0]
        assert pdf_bytes.startswith(b"%PDF-"), "returned file is not a valid PDF"
        print(f"  -> user can download: {pdf_path.name}")

        # -- Scenario 3: the user says "only page 1" --
        print("\n=== Scenario 3: 'only page 1' -> pdf_extract_pages ===")
        r = await client.call_tool("pdf_extract_pages", {
            "pages": "1", "file_content": base64.b64encode(pdf_bytes).decode(),
            "file_name": "converted.pdf", "mime_type": "application/pdf",
        })
        for b in r.content:
            print("  " + describe(b))

        # -- Scenario 4: the user insists the layout must survive --
        # Lossy paths are allowed by default, so the refusal needs
        # allow_quality_loss=false.
        print("\n=== Scenario 4: 'turn this PDF back into Word, keep the layout' -> "
              "should refuse and guide the AI ===")
        try:
            await client.call_tool("convert_document", {
                "target_format": "docx", "output_name": "report",
                "allow_quality_loss": False,
                "file_content": base64.b64encode(pdf_bytes).decode(),
                "file_name": "converted.pdf", "mime_type": "application/pdf",
            })
            print("  !! was not refused")
        except Exception as e:
            print(f"  error seen by the AI: {str(e)[:260]}")

        # -- Scenario 5: the user says "I know the layout will suffer, do it anyway" --
        print("\n=== Scenario 5: same as above with allow_quality_loss=true ===")
        r = await client.call_tool("convert_document", {
            "target_format": "docx", "output_name": "report",
            "allow_quality_loss": True,
            "file_content": base64.b64encode(pdf_bytes).decode(),
            "file_name": "converted.pdf", "mime_type": "application/pdf",
        })
        print("  " + describe(r.content[0]))
        got = save_files(r, "downgraded")
        assert got and got[0][1].startswith(b"PK\x03\x04"), "returned file is not a valid docx"
        print(f"  -> user can download: {got[0][0].name} (valid docx)")

        # -- Scenario 6: capability query --
        print("\n=== Scenario 6: 'which formats do you support' -> list_supported_conversions ===")
        r = await client.call_tool("list_supported_conversions",
                                   {"source_format": "docx"})
        print("  " + r.content[0].text[:200])

        # -- Scenario 7: "merge these two and number the pages" --
        # Exercises the image's fonts: the Chinese header must come out as text with
        # every font embedded (fonts-droid-fallback), not as a substituted CID font.
        print("\n=== Scenario 7: 'merge these and number the pages' -> pdf_merge, "
              "pdf_page_numbers ===")
        pdf_b64 = base64.b64encode(pdf_bytes).decode()
        r = await client.call_tool("pdf_merge", {"files": [
            {"file_content": pdf_b64, "file_name": "第一份.pdf"},
            {"file_content": pdf_b64, "file_name": "second.pdf"},
        ]})
        print("  " + describe(r.content[0]))
        merged = save_files(r, "merged")[0][1]
        r = await client.call_tool("pdf_page_numbers", {
            "number_format": "{page} / {total}", "header_text": "供應商評估 Vendor Review",
            "file_content": base64.b64encode(merged).decode(), "file_name": "merged.pdf",
        })
        print("  " + describe(r.content[0]))
        numbered_path, _ = save_files(r, "numbered")[0]
        text = subprocess.run(["pdftotext", str(numbered_path), "-"], capture_output=True,
                              text=True, check=True).stdout
        # pdftotext may drop the spaces around the slash; the glyphs are what matter
        assert "供應商評估 Vendor Review" in text and "1/2" in text.replace(" ", ""), text[:300]
        fonts = subprocess.run(["pdffonts", str(numbered_path)], capture_output=True,
                               text=True, check=True).stdout
        rows = fonts.splitlines()[2:]
        assert any("DroidSansFallback" in row for row in rows), fonts
        assert all(row.split()[-5] == "yes" for row in rows), fonts   # the emb column
        print(f"  -> header and numbers drawn with embedded fonts ({len(rows)} fonts)")

        # -- Scenario 8: "send me page 1 as a picture" --
        print("\n=== Scenario 8: 'page 1 as a picture' -> pdf_to_images ===")
        r = await client.call_tool("pdf_to_images", {
            "pages": "1", "dpi": 100,
            "file_content": base64.b64encode(pdf_bytes).decode(),
            "file_name": "report.pdf", "mime_type": "application/pdf",
        })
        for b in r.content:
            print("  " + describe(b))
        got = save_files(r, "page")
        assert got and got[0][1].startswith(b"\x89PNG"), "returned file is not a PNG"

        # -- Scenario 9: "put that picture back into a PDF" --
        print("\n=== Scenario 9: 'make a PDF of this picture' -> images_to_pdf ===")
        r = await client.call_tool("images_to_pdf", {
            "page_size": "a4", "file_content": base64.b64encode(got[0][1]).decode(),
            "file_name": "report_p1.png",
        })
        for b in r.content:
            print("  " + describe(b))
        got = save_files(r, "imaged")
        assert got and got[0][1].startswith(b"%PDF-"), "returned file is not a PDF"

        # -- Scenario 10: links and file_id (the server's default delivery, `auto`) --
        # A small result comes back inline AND as a link with a file_id; the link
        # downloads the same bytes, and the next tool takes the file_id instead of the
        # bytes. Skipped when the server runs with MORPHYARD_RESULT_DELIVERY=inline.
        links = [b for b in r.content if type(b).__name__ == "ResourceLink"]
        if not links:
            print("\n=== Scenario 10 skipped: the server returns no links (delivery inline) ===")
        else:
            print("\n=== Scenario 10: download the link, chain by file_id -> pdf_rotate ===")
            link_origin = str(links[0].uri).split("/files/", 1)[0]
            assert URL.startswith(link_origin + "/"), (
                f"the link points at {link_origin}, not at the server under test ({URL}): "
                "start it with MORPHYARD_BASE_URL (or MORPHYARD_PUBLIC_URL) set to its own address")
            with urllib.request.urlopen(str(links[0].uri)) as response:
                downloaded = response.read()
            assert downloaded == got[0][1], "the link does not download the inline bytes"
            file_id = links[0].description.rsplit("file_id ", 1)[1]
            assert file_id in r.content[0].text, "the text does not name the file_id"
            r = await client.call_tool("pdf_rotate", {"degrees": 90, "file_id": file_id})
            for b in r.content:
                print("  " + describe(b))
            assert save_files(r, "rotated")[0][1].startswith(b"%PDF-")
            print(f"  -> link downloaded {len(downloaded)}B identical; {file_id} chained")

        # -- Scenario 11: "I scanned this, make it searchable" --
        print("\n=== Scenario 11: 'make this scan searchable' -> pdf_ocr ===")
        r = await client.call_tool("pipeline", {
            "file_content": base64.b64encode(pdf_bytes).decode(), "file_name": "report.pdf",
            "steps": [{"tool": "pdf_to_images", "args": {"dpi": 200, "image_format": "jpg"}},
                      {"tool": "images_to_pdf", "args": {}}, {"tool": "pdf_ocr", "args": {}}],
        })
        for b in r.content:
            print("  " + describe(b))
        scan_path, _ = save_files(r, "searchable")[0]
        text = subprocess.run(["pdftotext", "-raw", str(scan_path), "-"], capture_output=True,
                              text=True, check=True).stdout
        # The title and the table. Not the bullet lines below them: with chi_tra+eng Tesseract
        # reads a few lines in a hundred as English, and those two are among them (docs/tools.md).
        for words in ("供應商評估報告", "甲公司", "總分"):
            assert words in text, f"{words} is not in the text layer: {text[:400]}"
        print("  -> the Chinese text of the scan can be searched")

    print(f"\nAll scenarios passed. Output files are in {WORK}")


asyncio.run(main())
