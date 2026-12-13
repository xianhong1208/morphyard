"""Run the real PDF geometry extraction through the conversion service."""

import base64
import csv
import io
from decimal import Decimal
from unittest.mock import patch

import pytest
from PIL import Image
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from src.domain.convert import registry
from src.domain.convert.service import convert_artifact
from src.domain.convert.types import ConversionFailedError, NoConversionPathError
from src.domain.operations.convert_ops import fidelity_warning

HEADER = ("ID", "Memo", "Amount")


def _draw_grid(pdf, header=HEADER, rows=(("00017", "Stock | West", "-6.25"),),
               *, y=700, fault=None):
    xs = (36, 120, 360, 450)
    if fault == "open_right":
        xs += (525,)
    all_rows = [header, *rows]
    bottom = y - 28 * len(all_rows)
    horizontal_count = len(all_rows) if fault == "open_bottom" else len(all_rows) + 1
    for row_number in range(horizontal_count):
        height = y - 28 * row_number
        pdf.line(xs[0], height, xs[-1], height)
    verticals = xs[:-1] if fault == "open_right" else xs
    for x in verticals:
        top = y - 28 if fault == "merged" and x == xs[1] else y
        pdf.line(x, bottom, x, top)
    for row_number, row in enumerate(all_rows):
        for col, value in enumerate(row):
            start = xs[col] + 6
            if fault == "crossing" and row_number == 1 and col == 0:
                start = xs[1] - 2
            pdf.drawString(start, y - 28 * row_number - 18, value)


def _grid_with_subtotal(pdf, subtotal, rows):
    _draw_grid(pdf, rows=rows)
    pdf.line(36, 600, 450, 600)
    pdf.drawString(42, 581, "Subtotal")
    pdf.drawString(366, 581, subtotal)


def _make_pdf(*pages):
    blob = io.BytesIO()
    pdf = canvas.Canvas(blob, pageCompression=1)
    for draw in pages:
        pdf.setFont("Helvetica", 11)
        draw(pdf)
        pdf.showPage()
    pdf.save()
    return blob.getvalue()


async def _convert(pdf, **opts):
    return await convert_artifact(
        base64.b64encode(pdf).decode(), "adjustments.pdf", "application/pdf", "csv", **opts,
    )


@pytest.mark.asyncio
async def test_extract_consistent_tables_as_one_csv_with_source_page():
    pdf = _make_pdf(
        lambda page: _grid_with_subtotal(page, "35.25", (
            ("00017", 'Crédit | West, "Bin 7"', "-6.25"),
            ("00018", "", "41.50"),
        )),
        lambda page: _grid_with_subtotal(page, "40.75", (
            ("00019", "Recount", "+42.75"),
            ("00020", "", "-2.00"),
        )),
    )
    output, plan = await _convert(pdf)
    assert output.fmt == "csv"
    rows = list(csv.reader(io.StringIO(output.data.decode("utf-8"))))
    assert rows == [
        ["source_page", "ID", "Memo", "Amount"],
        ["1", "00017", 'Crédit | West, "Bin 7"', "-6.25"],
        ["1", "00018", "", "41.50"],
        ["2", "00019", "Recount", "+42.75"],
        ["2", "00020", "", "-2.00"],
    ]
    assert [sum(Decimal(row[-1]) for row in rows[1:] if row[0] == page)
            for page in ("1", "2")] == [Decimal("35.25"), Decimal("40.75")]
    assert registry.format_path(plan) == "pdf → csv"
    assert [route.engine for route in plan] == ["pdf-tables"]
    warning = fidelity_warning(plan)
    assert "Import columns as text" in warning
    assert "images are preserved" not in warning


def _raster_page(pdf):
    pdf.drawInlineImage(Image.new("RGB", (20, 20), "white"), 36, 700)


def _mixed_page(pdf):
    _draw_grid(pdf)
    _raster_page(pdf)


def _unmapped_cid_font(pdf):
    pdfmetrics.registerFont(UnicodeCIDFont("MSung-Light"))
    pdf.setFont("MSung-Light", 11)
    _draw_grid(pdf, rows=(("00017", "報表", "-6.25"),))


def _open_bottom(pdf):
    _draw_grid(pdf, rows=(("00017", "Stock | West", "-6.25"), ("00018", "New", "4.00")),
               fault="open_bottom")


def _open_right(pdf):
    _draw_grid(pdf, header=(*HEADER, "Variance"),
               rows=(("00017", "Stock | West", "-6.25", "4.00"),), fault="open_right")


def _multiple_tables(pdf):
    _draw_grid(pdf)
    _draw_grid(pdf, y=600)


@pytest.mark.asyncio
@pytest.mark.parametrize(("draw", "reason"), [
    (lambda pdf: _draw_grid(pdf, header=("Code", "Memo", "Amount")), "headers differ"),
    (lambda pdf: _draw_grid(pdf, header=("ID", "Memo", "")), "unique, populated headers"),
    (lambda pdf: _draw_grid(pdf, header=("ID", "ID", "Amount")), "unique, populated headers"),
    (lambda pdf: _draw_grid(pdf, header=("source_page", "Memo", "Amount")),
     "unique, populated headers"),
    (lambda pdf: _draw_grid(pdf, rows=(("", "", ""),)), "no selectable data rows"),
    (lambda pdf: _draw_grid(pdf, fault="merged"), "rectangular grid"),
    (lambda pdf: _draw_grid(pdf, fault="crossing"), "crosses a cell border"),
    (_multiple_tables, "exactly one ruled table"),
    (_open_bottom, "grid rules continue beyond"),
    (_open_right, "grid rules continue beyond"),
    (_raster_page, "without raster images"),
    (_mixed_page, "without raster images"),
    (_unmapped_cid_font, "no usable Unicode mapping"),
    (lambda pdf: pdf.drawString(36, 700, "unruled text"), "exactly one ruled table"),
])
async def test_bad_later_page_rejects_the_entire_conversion(draw, reason):
    with pytest.raises(ConversionFailedError, match=f"Page 2: .*{reason}"):
        await _convert(_make_pdf(_draw_grid, draw))


@pytest.mark.asyncio
async def test_expired_time_budget_stops_without_output():
    with pytest.raises(ConversionFailedError, match="timed out"):
        await _convert(_make_pdf(_draw_grid), timeout=0)


def test_pdf_csv_is_advertised_but_never_chained():
    assert "csv" in registry.capability_matrix()["pdf"]
    for prefer_fidelity in (True, False):
        with patch.object(registry, "_is_usable", return_value=True):
            [route] = registry.plan_conversion("pdf", "csv", prefer_fidelity)
            assert route.engine == "pdf-tables"
            markdown = registry.plan_conversion("pdf", "md", prefer_fidelity)
            assert "Images from the original document" in fidelity_warning(markdown)
            with pytest.raises(NoConversionPathError):
                registry.plan_conversion("pdf", "xlsx", prefer_fidelity)
            with pytest.raises(NoConversionPathError):
                registry.plan_conversion("png", "csv", prefer_fidelity)
