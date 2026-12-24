"""Tesseract OCR engine: text recognition for images and scanned PDFs

Why it is needed: firecrawl, the text-extraction engine, does not read images at
all, and it rejects scanned PDFs because their pages are images with no text
layer. Both inputs are extremely common in business settings (scanned
contracts, photographed forms); without OCR the whole path is a dead end.

The tesseract CLI is called directly rather than through pytesseract: CliEngine
already handles subprocesses, timeouts and temp directories, and an extra
Python wrapper is just one more dependency.
"""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

from src.domain.convert.engines import base
from src.domain.convert.engines.base import CliEngine, Workspace
from src.domain.convert.engines.discovery import find_binary
from src.domain.convert.types import IMAGE_FORMATS, ConversionFailedError
from src.log import get_mcptools_logger

logger = get_mcptools_logger()

# Load the Traditional Chinese and English models together by default. Chinese
# documents routinely mix in English terms, and chi_tra alone recognizes English
# poorly.
DEFAULT_LANGS = "chi_tra+eng"

# Page limit for scanned PDFs. Every page has to be rasterized and then OCRed,
# which is expensive; a 300-page scan would run into the timeout, so it is
# better to tell the user explicitly.
MAX_OCR_PAGES = 30

# Rasterization resolution. 150 DPI is the practical balance between OCR
# accuracy and speed; below 120 the recognition rate for CJK text drops
# noticeably.
RASTER_DPI = 150

# Tesseract page segmentation modes. "One column" reads straight across the
# page, which keeps the rows of tables and forms together; "automatic" looks for
# columns, which articles in columns need, but it drops or reorders the cells of
# tables without lines.
PSM_ONE_COLUMN = "4"
PSM_AUTOMATIC = "3"

# When a page counts as text in columns: at least this many lines are split by a
# gap wider than COLUMN_GAP, and the pieces are at least COLUMN_WIDTH wide (both
# in word heights). On the pages measured for #118, table cells were 2 to 4
# heights wide and text columns 12 or more.
MIN_SPLIT_LINES = 3
COLUMN_GAP = 1.5
COLUMN_WIDTH = 8


def pages_with_columns(tsv: str) -> list[int]:
    """The pages (from 1) whose text is in columns, from the TSV of a one-column run"""
    pages = defaultdict(lambda: defaultdict(list))
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE):
        # Only the rows of words have text. Words without a letter or digit are
        # usually table rules or specks.
        if any(c.isalnum() for c in row["text"] or ""):
            line = row["block_num"], row["par_num"], row["line_num"]
            left = int(row["left"])
            pages[int(row["page_num"])][line].append(
                (left, left + int(row["width"]), int(row["height"]))
            )
    return [number for number, lines in pages.items() if _has_columns(list(lines.values()))]


def _has_columns(lines: list[list[tuple[int, int, int]]]) -> bool:
    """`lines` holds the (left, right, height) of each word, line by line"""
    height = median(h for words in lines for _, _, h in words)
    split_lines = 0
    widths = []
    for words in lines:
        words = sorted(words)
        pieces = [list(words[0][:2])]
        for left, right, _ in words[1:]:
            if left - pieces[-1][1] > COLUMN_GAP * height:
                pieces.append([left, right])
            else:
                pieces[-1][1] = max(right, pieces[-1][1])
        if len(pieces) > 1:
            split_lines += 1
            widths += [right - left for left, right in pieces]
    return split_lines >= MIN_SPLIT_LINES and median(widths) >= COLUMN_WIDTH * height


class OcrEngine(CliEngine):
    """tesseract (images) + pdftoppm (PDF rasterization)"""

    name = "ocr"
    binary = "tesseract"

    def is_available(self) -> bool:
        """Image OCR only needs tesseract; PDF OCR additionally needs poppler's pdftoppm"""
        return find_binary("tesseract") is not None

    def can_ocr_pdf(self) -> bool:
        return self.is_available() and find_binary("pdftoppm") is not None

    async def convert(self, data: bytes, src: str, dst: str, **opts) -> bytes:
        if dst not in ("md", "txt"):
            raise ConversionFailedError(self.name, src, dst, "OCR only produces text")

        langs = opts.get("ocr_lang", DEFAULT_LANGS)
        timeout = base.resolve_timeout(opts, 300)

        if src == "pdf":
            text = await self._ocr_pdf(data, langs, timeout)
        elif src in IMAGE_FORMATS:
            text = await self._ocr_image(data, src, langs, timeout)
        else:
            raise ConversionFailedError(
                self.name, src, dst, f"OCR cannot handle '{src}'"
            )

        if not text.strip():
            raise ConversionFailedError(
                self.name, src, dst,
                "OCR recognized no text. The page may be blank, the image quality "
                "too low, or the document language not covered by the installed "
                "recognition models.",
            )
        return text.encode("utf-8")

    async def _ocr_image(self, data: bytes, fmt: str, langs: str, timeout: int) -> str:
        with Workspace() as ws:
            ws.write(f"input.{fmt}", data)
            return await self._recognize(ws, f"input.{fmt}", langs, fmt, timeout)

    async def _recognize(self, ws: Workspace, image: str, langs: str,
                         src: str, timeout: int) -> str:
        """The text of one image: read across the page; pages with columns again, by column"""
        out = Path(image).stem + "-text"

        async def run(psm: str) -> str:
            # tesseract's output argument has no extension; it appends .txt and
            # .tsv itself. The formats are set with -c because the `txt` and `tsv`
            # config files are missing from a folder that holds only models.
            await self._run_command(
                [self.resolved_binary(), image, out, "-l", langs, "--psm", psm,
                 "-c", "tessedit_create_txt=1", "-c", "tessedit_create_tsv=1"],
                cwd=ws.path, src=src, dst="md", timeout=timeout,
            )
            return ws.read(f"{out}.txt").decode("utf-8", errors="replace")

        text = await run(PSM_ONE_COLUMN)
        columns = pages_with_columns(ws.read(f"{out}.tsv").decode("utf-8", errors="replace"))
        if not columns:
            return text
        # A TIFF can hold several pages; tesseract puts a form feed between them.
        pages = text.split("\f")
        by_column = (await run(PSM_AUTOMATIC)).split("\f")
        for number in columns:
            pages[number - 1] = by_column[number - 1]
        return "\f".join(pages)

    async def _ocr_pdf(self, data: bytes, langs: str, timeout: int) -> str:
        pdftoppm = find_binary("pdftoppm")
        if not pdftoppm:
            raise ConversionFailedError(
                self.name, "pdf", "md",
                "PDF OCR requires poppler-utils (pdftoppm), which is not installed "
                "in this environment",
            )

        with Workspace() as ws:
            ws.write("input.pdf", data)

            # Rasterize first. -r sets the DPI, -png the format, and the trailing
            # 'page' is the file name prefix: output is page-01.png / page-02.png ...
            await self._run_command(
                [pdftoppm, "-png", "-r", str(RASTER_DPI),
                 "-l", str(MAX_OCR_PAGES), "input.pdf", "page"],
                cwd=ws.path, src="pdf", dst="md", timeout=timeout,
            )

            pages = sorted(ws.path.glob("page-*.png"))
            if not pages:
                raise ConversionFailedError(
                    self.name, "pdf", "md", "pdftoppm produced no page images"
                )

            logger.info(f"[ocr] rasterized {len(pages)} page(s) at {RASTER_DPI} DPI")

            # OCR page by page. Running pages concurrently saturates the CPU and
            # drags down every other concurrent request, and tesseract is already
            # multi-threaded, so sequential processing is faster overall.
            chunks = []
            for idx, page in enumerate(pages, start=1):
                text = await self._recognize(ws, page.name, langs, "pdf", timeout)
                chunks.append(f"<!-- page {idx} -->\n\n{text.strip()}")

            truncated = ""
            if len(pages) >= MAX_OCR_PAGES:
                truncated = (
                    f"\n\n---\n\n⚠️ Only the first {MAX_OCR_PAGES} pages were recognized. "
                    f"For later pages, extract that range with pdf_extract_pages first "
                    f"and send it for OCR."
                )
            return "\n\n".join(chunks) + truncated
