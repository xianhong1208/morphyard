"""Searchable PDF: an invisible text layer over scanned pages (#41)

OCRmyPDF does the work, run as a separate program like the other engines: a
timeout or a cancelled request then kills it together with the Tesseract
processes it started, and its libraries never run inside the server.

What is decided here rather than left to OCRmyPDF's defaults:

- Encrypted and signed files are refused first. OCRmyPDF drops the restrictions
  of a PDF that opens without a password, and a new text layer breaks a signature.
- `--skip-text`: a page that already has text is left as it is.
- Layout mode 4. Tesseract's default (3) takes blocks of text for pictures and
  drops them without an error: on some table pages it found 35 % of the characters or
  fewer, where mode 4 found 76 % or more, with no difference on letters.
- Pages below 300 DPI are drawn at 300 for the recognition only. Tesseract 5.5.0, the
  version in the Docker image, garbled 28 of 144 Chinese lines at 200 DPI and 3 when
  they were enlarged to 300; 5.3.4 garbled 1.
- Large pages are made smaller for the recognition only. Above about 300 DPI on
  A4, Tesseract misses large characters; the page image itself is not touched.
- `--rotate-pages-threshold 2`: the default (14) leaves short sideways pages as
  they are.

The text is read with Poppler before and after, because a page on which nothing
was recognised is not an error for OCRmyPDF, and the user has to be told.
"""

import asyncio
import importlib.util
import os
import re
import sys
from dataclasses import dataclass

from src.domain.convert.engines import base
from src.domain.convert.engines.base import CliEngine, Workspace
from src.domain.convert.engines.discovery import find_binary
from src.domain.convert.engines.ocr import DEFAULT_LANGS
from src.domain.convert.pdf_secure import PdfSecureError, open_unencrypted
from src.domain.convert.types import ConversionFailedError

# Pages recognised per call; pages that already have text do not count.
MAX_SEARCHABLE_PAGES = 100
# Pages worked on at the same time: 12 pages took 21 s with 1, 11 s with 2.
PARALLEL_PAGES = 2
TIMEOUT_SEC = 900
OCR_DPI = 300
MAX_OCR_IMAGE_SIDE = 3508   # pixels; A4 at 300 DPI

_LANGUAGES = re.compile(r"[A-Za-z]\w*(\+[A-Za-z]\w*)*", re.ASCII)


@dataclass
class SearchablePdf:
    data: bytes
    pages: int
    already_text: int        # pages that had text and were left alone
    recognised: int          # pages that got text now
    without_text: list[int]  # 1-based pages that still have none


class _OcrMyPdf(CliEngine):
    name = "ocrmypdf"

    def missing(self) -> list[str]:
        found = {"ocrmypdf": importlib.util.find_spec("ocrmypdf"),
                 "tesseract": find_binary("tesseract"), "pdftotext": find_binary("pdftotext")}
        return [name for name, where in found.items() if not where]

    def is_available(self) -> bool:
        return not self.missing()

    async def pages_with_text(self, ws: Workspace, name: str, timeout: int) -> list[bool]:
        await self._run_command(
            [find_binary("pdftotext") or "pdftotext", "-q", "-enc", "UTF-8", name, "text.txt"],
            cwd=ws.path, src="pdf", dst="pdf", timeout=timeout)
        # One form feed ends each page
        pages = ws.read("text.txt").decode("utf-8", errors="replace").split("\f")[:-1]
        return [bool(page.strip()) for page in pages]

    async def recognise(self, ws: Workspace, languages: str, timeout: int) -> None:
        # -P: the working folder holds the user's file and must not be a place Python imports from
        await self._run_command(
            [sys.executable, "-P", "-m", "ocrmypdf", "--quiet", "--output-type", "pdf",
             "--rasterizer", "pypdfium", "--oversample", str(OCR_DPI),
             "--skip-text", "--jobs", str(PARALLEL_PAGES),
             "--rotate-pages", "--rotate-pages-threshold", "2",
             "--tesseract-pagesegmode", "4", "--tesseract-downsample-large-images",
             "--tesseract-downsample-above", str(MAX_OCR_IMAGE_SIDE),
             "--language", languages, "input.pdf", "output.pdf"],
            cwd=ws.path, src="pdf", dst="pdf", timeout=timeout,
            # Its page images go into the workspace: killed, it cannot remove them itself
            env={**os.environ, "TMPDIR": str(ws.path), "TEMP": str(ws.path), "TMP": str(ws.path)})

    async def convert(self, data: bytes, src: str, dst: str, **opts) -> bytes:
        raise ConversionFailedError(self.name, src, dst, "use make_searchable()")


_OCRMYPDF = _OcrMyPdf()


def check_languages(languages: str) -> str:
    """Tesseract language names joined with '+', as they go on the command line"""
    value = (languages or "").strip() or DEFAULT_LANGS
    if not _LANGUAGES.fullmatch(value):
        raise PdfSecureError(
            f"languages must be Tesseract language names joined with '+', e.g. "
            f"'{DEFAULT_LANGS}', got '{value[:100]}'.")
    return value


def _check_file(data: bytes) -> int:
    """Refuse what must not be changed; returns the number of pages"""
    with open_unencrypted(data) as pdf:
        form = pdf.Root.get("/AcroForm")
        if form is not None and int(form.get("/SigFlags", 0)) & 1:
            raise PdfSecureError(
                "This PDF is digitally signed, and adding text to it would make the signature "
                "invalid. Ask the user for an unsigned copy, or print it to a new PDF first.",
                "PDF_SIGNED")
        return len(pdf.pages)


async def make_searchable(data: bytes, languages: str = DEFAULT_LANGS, **opts) -> SearchablePdf:
    """Add a text layer to the pages that have no text"""
    languages = check_languages(languages)
    if missing := _OCRMYPDF.missing():
        raise PdfSecureError(
            f"This server cannot make PDFs searchable: {', '.join(missing)} not installed.",
            "PDF_ENGINE_MISSING")
    pages = await asyncio.to_thread(_check_file, data)
    timeout = base.resolve_timeout(opts, TIMEOUT_SEC)

    with Workspace() as ws:
        ws.write("input.pdf", data)
        before = await _OCRMYPDF.pages_with_text(ws, "input.pdf", timeout)
        scanned = before.count(False)
        if not scanned:
            return SearchablePdf(data, pages, pages, 0, [])
        if scanned > MAX_SEARCHABLE_PAGES:
            raise PdfSecureError(
                f"{scanned} pages of this PDF have no text; at most {MAX_SEARCHABLE_PAGES} can be "
                "recognised per call. Use pdf_split or pdf_extract_pages, run this on each part, "
                "and put the parts together with pdf_merge.", "PDF_TOO_MANY_PAGES")
        await _OCRMYPDF.recognise(ws, languages, timeout)
        after = await _OCRMYPDF.pages_with_text(ws, "output.pdf", timeout)
        without = [n for n, text in enumerate(after, start=1) if not text]
        recognised = scanned - len(without)
        return SearchablePdf(ws.read("output.pdf") if recognised else data,
                             pages, pages - scanned, recognised, without)
