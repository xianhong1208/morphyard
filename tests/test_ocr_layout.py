"""How the OCR engine reads a page: across it, or column by column (#118)"""

import shutil

import pytest

from src.domain.convert.engines import ocr

HEADER = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num"
          "\tleft\ttop\twidth\theight\tconf\ttext")
HEIGHT = 20


def _tsv(*pages: list[list[tuple[int, int, str]]]) -> str:
    """Tesseract's TSV; each page is a list of lines, each line a list of (left, width, text)"""
    rows = [HEADER]
    for page, lines in enumerate(pages, start=1):
        rows.append(f"1\t{page}\t0\t0\t0\t0\t0\t0\t1200\t1700\t-1\t")
        for n, words in enumerate(lines, start=1):
            for w, (left, width, text) in enumerate(words, start=1):
                rows.append(f"5\t{page}\t1\t1\t{n}\t{w}\t{left}\t{n * 30}\t{width}\t{HEIGHT}\t90\t{text}")
    return "\n".join(rows) + "\n"


# Two columns, each 20 word heights wide and made of two words 10 px apart.
COLUMNS = [[(100, 195, "left"), (305, 195, "text"), (600, 195, "right"), (805, 195, "text")]] * 5
# Three cells, each 3 word heights wide.
TABLE = [[(100, 60, "item"), (400, 60, "12"), (700, 60, "340")]] * 5
PLAIN = [[(100, 300, "one"), (410, 300, "line"), (720, 300, "across")]] * 5


@pytest.mark.parametrize(("page", "columns"), [
    (COLUMNS, True),
    (TABLE, False),
    (PLAIN, False),
    (COLUMNS[:3], True),
    (COLUMNS[:2] + PLAIN, False),
    ([], False),
], ids=["columns", "table", "plain", "three-lines", "two-lines", "blank"])
def test_which_pages_have_columns(page, columns):
    """TC-OCR-012: wide pieces side by side are columns; table cells and plain lines are not"""
    assert ocr.pages_with_columns(_tsv(page)) == ([1] if columns else [])


def test_specks_do_not_split_a_line():
    """TC-OCR-013: marks without a letter or digit (table rules, dirt) are not text"""
    page = [[(100, 400, "text"), (900, 200, "|")]] * 5
    assert ocr.pages_with_columns(_tsv(page)) == []


def test_a_quote_mark_does_not_swallow_the_rows_after_it():
    """TC-OCR-014: Tesseract does not quote its TSV, so a lone " is only a character"""
    page = [[(100, 60, '"x')]] + COLUMNS
    assert ocr.pages_with_columns(_tsv(page)) == [1]


def _engine(monkeypatch, tsv: str, across: str, by_column: str) -> tuple[ocr.OcrEngine, list[str]]:
    """An engine whose Tesseract writes these results, and the layout modes it was run with"""
    engine, modes = ocr.OcrEngine(), []

    async def run(argv, cwd, **_):
        mode = argv[argv.index("--psm") + 1]
        modes.append(mode)
        (cwd / f"{argv[2]}.txt").write_text(across if mode == "4" else by_column, encoding="utf-8")
        (cwd / f"{argv[2]}.tsv").write_text(tsv, encoding="utf-8")

    monkeypatch.setattr(engine, "resolved_binary", lambda: "tesseract")
    monkeypatch.setattr(engine, "_run_command", run)
    return engine, modes


@pytest.mark.asyncio
async def test_a_table_is_read_once_across_the_page(monkeypatch):
    """TC-OCR-015: a page without columns costs one run and keeps its rows"""
    engine, modes = _engine(monkeypatch, _tsv(TABLE), "item 12 340", "item\n12\n340")
    assert await engine.convert(b"x", "png", "txt") == b"item 12 340"
    assert modes == ["4"]


@pytest.mark.asyncio
async def test_only_the_pages_with_columns_are_read_by_column(monkeypatch):
    """TC-OCR-016: in a TIFF with several pages, each page gets the reading that suits it"""
    engine, modes = _engine(monkeypatch, _tsv(TABLE, [], COLUMNS), "A4\f\fC4", "A3\f\fC3")
    assert await engine.convert(b"x", "tiff", "txt") == b"A4\f\fC3"
    assert modes == ["4", "3"]


@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("tesseract"), reason="needs tesseract")
async def test_real_engine_keeps_table_rows_and_column_order():
    """TC-OCR-017: with the real Tesseract, a table without lines and a page in two columns"""
    import io

    from PIL import Image, ImageDraw, ImageFont

    def png(items) -> bytes:
        image = Image.new("L", (1240, 900), 255)
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(26)
        for x, y, text in items:
            draw.text((x, y), text, font=font, fill=0)
        out = io.BytesIO()
        image.save(out, "PNG", dpi=(150, 150))
        return out.getvalue()

    async def words(items) -> list[str]:
        return (await ocr.OcrEngine().convert(png(items), "png", "txt", ocr_lang="eng")).decode().split()

    table = [("Paper", "120", "Monday"), ("Pencil", "450", "Tuesday"), ("Folder", "780", "Friday"),
             ("Stapler", "310", "Sunday"), ("Marker", "640", "Thursday")]
    cells = [(x, 100 + 70 * i, cell) for i, row in enumerate(table)
             for x, cell in zip((100, 550, 950), row, strict=True)]
    assert await words(cells) == [cell for row in table for cell in row]

    left = ["The library opens at nine and", "closes at six on every working", "day of the week except when",
            "the building is being cleaned", "or repaired by the city staff"]
    right = ["Visitors may borrow four books", "for three weeks and return them", "to any branch in the region",
             "without paying a fee unless", "another reader has asked first"]
    lines = [(x, 100 + 40 * i, t) for x, side in ((100, left), (680, right)) for i, t in enumerate(side)]
    assert await words(lines) == " ".join(left + right).split()
