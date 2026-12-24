"""Operation: make a scanned PDF searchable (pdf_ocr.py)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from src.domain.convert import pdf_ocr
from src.domain.convert.limiter import conversion_slot
from src.domain.operations.base import (
    Arity,
    OpCall,
    Operation,
    OpResult,
    OutputFile,
    register,
)
from src.domain.operations.pdf_basic_ops import PDF, not_a_pdf

_PAGES_NAMED = 20   # pages without text listed one by one in the summary


class PdfOcrArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    languages: Annotated[str, Field(
        description="Languages in the scan, joined with '+': 'chi_tra' (Traditional Chinese), "
                    "'chi_sim' (Simplified Chinese), 'eng' (English). For a Simplified Chinese "
                    "document use 'chi_sim+eng'.")] = pdf_ocr.DEFAULT_LANGS


async def _pdf_ocr(call: OpCall) -> OpResult:
    source, args = call.inputs[0], call.args
    pdf_ocr.check_languages(args.languages)
    async with conversion_slot():
        r = await pdf_ocr.make_searchable(source.data, args.languages)

    if r.already_text == r.pages:
        return OpResult(
            summary=f"Nothing to do: all {r.pages} page(s) already have text, so the original "
                    "file is returned unchanged.",
            files=[OutputFile(r.data, "pdf", source.name)], notices=["already_searchable"])
    if not r.recognised:
        return OpResult(
            summary="No text was recognised, so the original file is returned unchanged. Tell the "
                    "user: the pages may be blank, the scan too faint, or the text in a language "
                    f"other than '{args.languages}' or written vertically.",
            files=[OutputFile(r.data, "pdf", source.name)], notices=["no_text_recognised"])

    summary = f"Searchable PDF: text recognised on {r.recognised} of {r.pages} page(s)."
    if r.already_text:
        summary += f" {r.already_text} page(s) already had text and were left as they were."
    if r.without_text:
        named = ", ".join(map(str, r.without_text[:_PAGES_NAMED]))
        more = len(r.without_text) - _PAGES_NAMED
        summary += (f" No text was found on page(s) {named}"
                    + (f" and {more} more" if more > 0 else "") + ".")
    summary += (" The pages look the same (sideways scans are turned upright). OCR makes mistakes: "
                "tell the user to check names and figures before relying on copied text.")
    return OpResult(summary=summary, files=[OutputFile(r.data, "pdf", f"{source.name}_searchable")],
                    notices=["some_pages_without_text"] if r.without_text else [])


register(Operation(
    name="pdf_ocr",
    title="Make a scanned PDF searchable (adds an invisible text layer)",
    args_model=PdfOcrArgs,
    arity=Arity.ONE_TO_ONE,
    run=_pdf_ocr,
    input_formats=PDF, output_formats=PDF, wrong_input=not_a_pdf,
))
