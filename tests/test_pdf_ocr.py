"""Scanned PDF to searchable PDF (pdf_ocr), #41.

Most tests replace the two programs (pdftotext and OCRmyPDF) with stand-ins, because the
unit-test machines have no OCR engine. TC-OCR-010 runs the real ones where they are installed;
scripts/mcp_smoke.py does so inside the Docker image.
"""

import asyncio
import io
import json
import shutil
import subprocess
import sys

import pikepdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from src.domain.convert import pdf_ocr
from src.domain.convert.pdf_secure import PdfSecureError
from src.domain.convert.types import ConversionFailedError
from src.domain.operations import Artifact, execute

HAS_ENGINES = pdf_ocr._OCRMYPDF.is_available()


def pdf(texts, **save) -> bytes:
    """A PDF whose page n stands for a page with (True) or without (False) text."""
    doc, out = pikepdf.new(), io.BytesIO()
    for _ in texts:
        doc.add_blank_page()
    doc.save(out, **save)
    return out.getvalue()


@pytest.fixture
def programs(monkeypatch):
    """Stand-ins: the pages' text before and after, and the calls that were made."""
    class Programs:
        before: list = []
        after: list = []
        calls: list = []

    state = Programs()
    state.calls = []

    async def run(argv, cwd, src, dst, timeout=0, env=None):
        state.calls.append((list(argv), env, cwd))
        if "ocrmypdf" in argv:
            (cwd / argv[-1]).write_bytes(b"%PDF-searchable")
            return
        pages = state.before if argv[-2] == "input.pdf" else state.after
        (cwd / argv[-1]).write_text("".join(("words" if p else " \n") + "\f" for p in pages))

    monkeypatch.setattr(pdf_ocr._OCRMYPDF, "_run_command", run)
    monkeypatch.setattr(pdf_ocr._OCRMYPDF, "missing", lambda: [])
    return state


def ocr(data, **args):
    source = Artifact(data=data, fmt="pdf", name="scan", file_name="scan.pdf")
    return asyncio.run(execute("pdf_ocr", args, [lambda: source]))


def ocr_calls(programs):
    return [c for c in programs.calls if "ocrmypdf" in c[0]]


def test_tc_ocr_001_a_scan_comes_back_searchable_under_its_own_name(programs):
    programs.before, programs.after = [False, False], [True, True]
    result = ocr(pdf([0, 0]))
    assert (result.files[0].data, result.files[0].name) == (b"%PDF-searchable", "scan_searchable")
    assert "2 of 2 page(s)" in result.summary and not result.notices


def test_tc_ocr_002_a_file_with_text_on_every_page_is_returned_unchanged(programs):
    programs.before = [True, True]
    data = pdf([1, 1])
    result = ocr(data)
    assert (result.files[0].data, result.files[0].name) == (data, "scan")
    assert result.notices == ["already_searchable"] and not ocr_calls(programs)


def test_tc_ocr_003_pages_that_still_have_no_text_are_named(programs):
    programs.before, programs.after = [True, False, False, False], [True, True, False, False]
    result = ocr(pdf([1, 0, 0, 0]))
    assert "1 of 4 page(s)" in result.summary and "page(s) 3, 4." in result.summary
    assert "1 page(s) already had text" in result.summary
    assert result.notices == ["some_pages_without_text"]


def test_tc_ocr_004_when_nothing_is_recognised_the_original_comes_back(programs):
    programs.before = programs.after = [False]
    data = pdf([0])
    result = ocr(data)
    assert (result.files[0].data, result.files[0].name) == (data, "scan")
    assert result.notices == ["no_text_recognised"]


def signed() -> bytes:
    doc, out = pikepdf.new(), io.BytesIO()
    doc.add_blank_page()
    doc.Root.AcroForm = pikepdf.Dictionary(SigFlags=3, Fields=pikepdf.Array())
    doc.save(out)
    return out.getvalue()


@pytest.mark.parametrize("data, code", [
    (pdf([0], encryption=pikepdf.Encryption(user="u", owner="o")), "PDF_PASSWORD_REQUIRED"),
    (pdf([0], encryption=pikepdf.Encryption(user="", owner="o")), "PDF_ENCRYPTED"),
    (signed(), "PDF_SIGNED"),
    (b"%PDF-1.7 broken", "PDF_UNREADABLE"),
], ids=["password", "restricted", "signed", "broken"])
def test_tc_ocr_005_files_that_must_not_be_changed_are_refused(programs, data, code):
    with pytest.raises(PdfSecureError) as e:
        ocr(data)
    assert e.value.error_code == code and not programs.calls


def test_tc_ocr_006_the_limit_counts_only_pages_without_text(programs):
    most = pdf_ocr.MAX_SEARCHABLE_PAGES
    programs.before = [False] * (most + 1)
    with pytest.raises(PdfSecureError) as e:
        ocr(pdf([0]))
    assert e.value.error_code == "PDF_TOO_MANY_PAGES" and not ocr_calls(programs)
    programs.before, programs.after = [True] * 50 + [False] * most, [True] * (50 + most)
    assert not ocr(pdf([0])).notices


def test_tc_ocr_007_languages_reach_the_engine_and_nothing_else_can(programs):
    programs.before, programs.after = [False], [True]
    ocr(pdf([0]))
    ocr(pdf([0]), languages="chi_sim+eng")
    used = [argv[argv.index("--language") + 1] for argv, _, _ in ocr_calls(programs)]
    assert used == ["chi_tra+eng", "chi_sim+eng"]
    for bad in ("--plugin=x", "eng;id", "../eng", "eng+", "eng eng", "eng\nx"):
        with pytest.raises(PdfSecureError) as e:
            ocr(pdf([0]), languages=bad)
        assert e.value.error_code == "PDF_INVALID_REQUEST"


def test_tc_ocr_008_a_server_without_the_engine_says_so(monkeypatch):
    monkeypatch.setattr(pdf_ocr, "find_binary", lambda name: None)
    with pytest.raises(PdfSecureError) as e:
        ocr(pdf([0]))
    assert e.value.error_code == "PDF_ENGINE_MISSING" and "tesseract" in str(e.value)


def test_tc_ocr_009_the_engines_temporary_files_stay_in_the_workspace(programs):
    """Killed on a timeout, OCRmyPDF cannot remove its page images; the workspace is removed."""
    programs.before, programs.after = [False], [True]
    ocr(pdf([0]))
    (_, env, cwd), = ocr_calls(programs)
    assert env["TMPDIR"] == str(cwd) and not cwd.exists()


def _chinese_font():
    if not shutil.which("fc-match"):
        return None
    out = subprocess.run(["fc-match", "-f", "%{family}|%{file}", "Noto Sans CJK TC"],
                         capture_output=True, text=True).stdout
    return out.split("|")[-1] if "Noto Sans CJK" in out else None


FONT = _chinese_font()


@pytest.mark.skipif(not (HAS_ENGINES and FONT), reason="needs OCRmyPDF, Tesseract, Poppler and a Chinese font")
def test_tc_ocr_010_real_scans_can_be_searched_and_look_the_same(tmp_path):
    """A 300-DPI table (Tesseract's default layout mode loses it), a sideways letter, a digital page."""
    font = ImageFont.truetype(FONT, 46)

    def scan(lines):
        page = Image.new("L", (2480, 3508), 248)
        for i, line in enumerate(lines):
            ImageDraw.Draw(page).text((220, 270 + i * 100), line, font=font, fill=35)
        return page

    table = scan(["品名　　數量　　單價", "筆記型電腦　　12　　35,000", "螢幕　　24　　6,800"])
    letter = scan(["採購合約書", "甲方：台灣範例股份有限公司", "付款條件：驗收合格後三十日內支付",
                   "Payment is due within 30 days", "本合約一式兩份，雙方各執一份為憑"])
    table.save(tmp_path / "in.pdf", "PDF", resolution=300, save_all=True,
               append_images=[letter.rotate(90, expand=True)])
    result = ocr((tmp_path / "in.pdf").read_bytes())
    assert "2 of 2 page(s)" in result.summary, result.summary
    (tmp_path / "out.pdf").write_bytes(result.files[0].data)

    text = subprocess.run(["pdftotext", "-raw", str(tmp_path / "out.pdf"), "-"],
                          capture_output=True, text=True, check=True).stdout
    for words in ("筆記型電腦", "35,000", "台灣範例股份有限公司", "三十日內", "within 30 days"):
        assert words in text, text

    def pixels(name):
        subprocess.run(["pdftoppm", "-l", "1", "-r", "60", "-gray", str(tmp_path / name),
                        str(tmp_path / f"{name}-p")], check=True)
        return next(tmp_path.glob(f"{name}-p*")).read_bytes()
    assert pixels("in.pdf") == pixels("out.pdf")


def test_tc_ocr_011_a_failure_of_the_engine_is_reported(monkeypatch):
    """The real command line with a file OCRmyPDF refuses: its own words reach the caller."""
    monkeypatch.setattr(pdf_ocr._OCRMYPDF, "missing", lambda: [])

    async def no_text(ws, name, timeout):
        (ws.path / "input.pdf").write_bytes(b"not a pdf")
        return [False]
    monkeypatch.setattr(pdf_ocr._OCRMYPDF, "pages_with_text", no_text)
    with pytest.raises(ConversionFailedError) as e:
        ocr(pdf([0]))
    assert e.value.details["engine"] == "ocrmypdf" and e.value.details["reason"]
    assert sys.executable not in json.dumps(e.value.details)
