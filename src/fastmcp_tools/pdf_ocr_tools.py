"""MCP tool: scanned PDF to searchable PDF (src/domain/operations/pdf_ocr_ops.py)"""

from fastmcp import FastMCP

from src.domain.convert.pdf_ocr import MAX_SEARCHABLE_PAGES
from src.fastmcp_tools.operation_tool import Reply, add_operation_tool, upload


def register_pdf_ocr_tools(mcp: FastMCP):
    """Register pdf_ocr."""

    add_operation_tool(mcp, "pdf_ocr", f"""Make a scanned PDF searchable: add an invisible text layer with OCR.

        The result is a PDF that looks the same, but its text can be searched,
        selected and copied. Use this when the user wants to search or copy from
        a scanned document and keep it as a PDF. To read the text yourself, use
        extract_text instead: it also handles scans.

        Pages that already have any text are left as they are, so run this before
        pdf_page_numbers or pdf_watermark: a scan with a page number stamped on it
        counts as a page with text. Encrypted PDFs need pdf_unlock first; signed
        PDFs are refused. At most {MAX_SEARCHABLE_PAGES} pages without text per call.
        Vertical text and handwriting are not recognised reliably.
        """, reply=Reply.FILES, returns=list, inputs=upload())
