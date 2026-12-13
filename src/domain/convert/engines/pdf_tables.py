"""Extract a consistent set of ruled PDF tables as a single UTF-8 CSV."""

import asyncio
import csv
import io
import time
from bisect import bisect_right
from itertools import pairwise, product
from threading import Event

from src.domain.convert.engines.base import DEFAULT_TIMEOUT_SEC, ConversionEngine, resolve_timeout
from src.domain.convert.types import ConversionFailedError

_SOURCE_PAGE = "source_page"
_MAX_PAGES = 100
_MAX_EDGES_PER_PAGE = 200
_MAX_CHARS_PER_PAGE = 20_000
_GRID_TOLERANCE = 1  # PDF points


class PdfTablesEngine(ConversionEngine):
    """PDF -> CSV using selectable glyphs and the PDF's vector cell borders."""

    name = "pdf-tables"

    def is_available(self) -> bool:
        try:
            import pdfplumber  # noqa: F401
        except ImportError:
            return False
        return True

    def can_handle(self, src: str, dst: str) -> bool:
        return (src, dst) == ("pdf", "csv") and self.is_available()

    async def convert(self, data: bytes, src: str, dst: str, **opts) -> bytes:
        if (src, dst) != ("pdf", "csv"):
            raise ConversionFailedError(self.name, src, dst, "only PDF -> CSV is supported")

        # Keep parsing off the event loop. If the request is cancelled, stop
        # at the next checkpoint instead of continuing through the document.
        stop = Event()
        deadline = time.monotonic() + resolve_timeout(opts, DEFAULT_TIMEOUT_SEC)

        def checkpoint() -> None:
            if stop.is_set() or time.monotonic() >= deadline:
                raise _failed("Table extraction timed out or was cancelled.")

        try:
            return await asyncio.to_thread(_to_csv, data, checkpoint)
        except ConversionFailedError:
            raise
        except Exception as exc:
            raise _failed("Could not read the PDF. Supply a readable, unencrypted PDF.") from exc
        finally:
            stop.set()


def _failed(reason: str) -> ConversionFailedError:
    return ConversionFailedError(PdfTablesEngine.name, "pdf", "csv", reason)


def _to_csv(data: bytes, checkpoint) -> bytes:
    import pdfplumber

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    header = None

    checkpoint()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if pdf.doc.encryption:
            raise _failed("Supply an unencrypted PDF.")
        if not 1 <= len(pdf.pages) <= _MAX_PAGES:
            raise _failed(f"Expected a PDF with 1 to {_MAX_PAGES} pages.")
        resources = _pdf_resources()
        pdf.rsrcmgr = resources
        for page in pdf.pages:
            checkpoint()
            page_number = page.page_number
            resources.unmapped_cid_fonts.clear()
            try:
                rows = _read_page(page, checkpoint, resources.unmapped_cid_fonts)
            finally:
                page.close()

            page_header, *body = rows
            if header is None:
                header = page_header
                writer.writerow([_SOURCE_PAGE, *header])
            elif page_header != header:
                raise _failed(f"Page {page_number}: the table headers differ from page 1.")
            writer.writerows([page_number, *row] for row in body)

    checkpoint()
    return output.getvalue().encode("utf-8")


def _pdf_resources():
    from pdfminer.cmapdb import FileUnicodeMap
    from pdfminer.pdffont import PDFCIDFont
    from pdfminer.pdfinterp import PDFResourceManager

    class TableResourceManager(PDFResourceManager):
        def __init__(self):
            super().__init__()
            self.unmapped_cid_fonts: set[str] = set()

        def get_font(self, objid, spec):
            font = super().get_font(objid, spec)
            # A generic CID map can return plausible but incorrect characters.
            if isinstance(font, PDFCIDFont) and not isinstance(font.unicode_map, FileUnicodeMap):
                self.unmapped_cid_fonts.add(font.fontname)
            return font

    return TableResourceManager()


def _read_page(page, checkpoint, unmapped_cid_fonts: set[str]) -> list[list[str]]:
    prefix = f"Page {page.page_number}: "
    if page.images or not page.chars:
        raise _failed(prefix + "expected a selectable-text page without raster images.")
    if len(page.edges) > _MAX_EDGES_PER_PAGE or len(page.chars) > _MAX_CHARS_PER_PAGE:
        raise _failed(prefix + "too many vector edges or text characters.")
    checkpoint()

    finder = page.debug_tablefinder({
        "snap_tolerance": _GRID_TOLERANCE,
        "join_tolerance": _GRID_TOLERANCE,
        "intersection_tolerance": _GRID_TOLERANCE,
    })
    if len(finder.tables) != 1:
        raise _failed(prefix + "expected exactly one ruled table.")
    table = finder.tables[0]
    cells = set(table.cells)
    xs = sorted({x for left, _, right, _ in cells for x in (left, right)})
    ys = sorted({y for _, top, _, bottom in cells for y in (top, bottom)})
    grid = {(left, top, right, bottom)
            for (left, right), (top, bottom) in product(pairwise(xs), pairwise(ys))}
    if (len(xs) < 3 or len(ys) < 3 or cells != grid or len(finder.cells) != len(cells)):
        raise _failed(prefix + "expected one complete rectangular grid without merged cells.")
    if _grid_has_dangling_rules(finder.edges, xs, ys):
        raise _failed(prefix + "grid rules continue beyond the closed cells.")
    if not _contains(page.cropbox, table.bbox):
        raise _failed(prefix + "the table extends outside the visible page.")

    for char in page.chars:
        bounds = (char["x0"], char["top"], char["x1"], char["bottom"])
        left, top, right, bottom = bounds
        if right <= xs[0] or bottom <= ys[0] or left >= xs[-1] or top >= ys[-1]:
            continue
        if char["fontname"] in unmapped_cid_fonts:
            raise _failed(prefix + "a table font has no usable Unicode mapping.")
        col, row = bisect_right(xs, left) - 1, bisect_right(ys, top) - 1
        if (col < 0 or row < 0 or not char["upright"] or char["text"].startswith("(cid:")
                or not _contains((xs[col], ys[row], xs[col + 1], ys[row + 1]), bounds)):
            raise _failed(prefix + "a table glyph is unreadable or crosses a cell border.")

    checkpoint()
    rows = table.extract()
    header, *body = rows
    labels = [label.strip().casefold() for label in header]
    if "" in labels or len(set(labels)) != len(labels) or _SOURCE_PAGE in labels:
        raise _failed(prefix + f"expected unique, populated headers other than '{_SOURCE_PAGE}'.")
    if not any(value for row in body for value in row):
        raise _failed(prefix + "the table has no selectable data rows.")
    return rows


def _grid_has_dangling_rules(edges, xs, ys) -> bool:
    # A table finder reports only closed cells. A continuation of one of
    # their rules can mark an open last row or outer column, even when those
    # closed cells by themselves form a complete rectangle.
    def extends(start, end, boundaries) -> bool:
        before = boundaries[0] - _GRID_TOLERANCE
        beyond = boundaries[-1] + _GRID_TOLERANCE
        return start < before <= end or start <= beyond < end

    for edge in edges:
        if edge["orientation"] == "v":
            if edge["x0"] in xs and extends(edge["top"], edge["bottom"], ys):
                return True
        elif edge["top"] in ys and extends(edge["x0"], edge["x1"], xs):
            return True
    return False


def _contains(outer, inner) -> bool:
    left, top, right, bottom = outer
    x0, y0, x1, y1 = inner
    return left <= x0 <= x1 <= right and top <= y0 <= y1 <= bottom
