"""The web app's API: list the tools, upload, run, download (`/api/web`).

    GET    /api/web/tools                    the file tools this caller may use, the conversions, the limits
    POST   /api/web/files                    body = the file's bytes, X-File-Name = its name (percent-encoded)
    GET    /api/web/files/{file_id}/content  download one of the caller's own files
    POST   /api/web/jobs                     {"tool", "options", "files": [file_id, ...]} -> 202 + the job
    GET    /api/web/jobs/{job_id}?wait=      the job; waits up to `wait` seconds for it to finish
    DELETE /api/web/jobs/{job_id}            stop it

Who the caller is: src/api/web/caller.py. How a run works: src/api/web/runs.py. A refusal is
{"error": code, "message": ...} (src/middleware/error_handler.py); the page goes by the code.

This API belongs to the web app and changes with it. Programs should use the MCP tools.
"""

from __future__ import annotations

import asyncio
import time
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import ValidationError

from src.api.router.files import attachment_headers
from src.api.router.uploads import receive_file
from src.api.web.caller import Caller, web_caller
from src.api.web.runs import RunRequest, file_view, job_view, list_tools, page_count, start_run
from src.domain.convert import service
from src.domain.convert.pdf_images import MAX_RENDER_PAGES
from src.domain.convert.pdf_pages import MAX_TEXT_CHARS, MAX_WATERMARK_IMAGE_MB
from src.domain.convert.registry import conversion_targets
from src.domain.exceptions import DomainException
from src.domain.files import PendingUpload, StoredFile, get_runtime, new_file_id, safe_name
from src.domain.jobs import get_jobs
from src.domain.operations.pdf_basic_ops import MAX_SPLIT_FILES
from src.domain.operations.sources import UnknownFileError
from src.fastmcp_tools.file_inputs import MAX_CALL_MB
from src.log import get_api_logger

logger = get_api_logger()

router = APIRouter(prefix="/api/web", tags=["Web app"], include_in_schema=False)

WebCaller = Annotated[Caller, Depends(web_caller)]

_MB = 1024 * 1024
# A run request is small, except for a watermark image (base64 in the options).
MAX_RUN_BODY = MAX_WATERMARK_IMAGE_MB * _MB * 4 // 3 + 64 * 1024


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/tools")
async def tools(caller: WebCaller, response: Response):
    _no_store(response)
    runtime, jobs = get_runtime(), get_jobs()
    return {
        "tools": await list_tools(caller),
        "conversions": await asyncio.to_thread(conversion_targets),
        "limits": {
            "max_file_mb": service.MAX_INPUT_MB,
            "max_call_mb": MAX_CALL_MB,
            "max_jobs": jobs.settings.max_per_owner,
            "keep_sec": runtime.store.default_ttl_sec,
            "max_split_files": MAX_SPLIT_FILES,
            "max_render_pages": MAX_RENDER_PAGES,
            "max_watermark_image_mb": MAX_WATERMARK_IMAGE_MB,
            "max_text_chars": MAX_TEXT_CHARS,
        },
    }


@router.post("/files", status_code=201)
async def upload(caller: WebCaller, request: Request, response: Response):
    _no_store(response)
    limit = int(service.MAX_INPUT_MB * _MB)
    declared = request.headers.get("content-length", "")
    pending = PendingUpload(
        file_id=new_file_id(), owner=caller.owner,
        name=safe_name(unquote(request.headers.get("x-file-name", ""))),
        # The room held in the store while the file comes in: its size, when the browser says it.
        max_bytes=min(int(declared), limit) if declared.isdigit() and int(declared) else limit,
        expires_at=time.time(),
    )
    stored = await receive_file(request, get_runtime(), pending, allowed_by="this server")
    if not isinstance(stored, StoredFile):
        return stored
    data = await asyncio.to_thread(_read, stored)
    fmt = await asyncio.to_thread(service.format_of, data, stored.name, stored.mime)
    return file_view(stored.file_id, stored.name, fmt, stored.mime, stored.size, stored.expires_at,
                     await page_count(fmt, data))


def _read(stored: StoredFile) -> bytes:
    with get_runtime().store.open(stored.file_id) as f:
        return f.read()


@router.get("/files/{file_id}/content")
async def download(file_id: str, caller: WebCaller):
    store = get_runtime().store
    meta = store.get(file_id, caller.owner)
    path = store.blob_path(file_id) if meta is not None else None
    if path is None:
        raise UnknownFileError(file_id)
    return FileResponse(path, media_type=meta.mime, headers=attachment_headers(meta.name))


async def _run_request(request: Request) -> RunRequest:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_RUN_BODY:
            raise DomainException("The request is too large. Upload files first and give their ids.",
                                  "request_too_large")
    try:
        return RunRequest.model_validate_json(bytes(body))
    except ValidationError:  # its text quotes the request, which may hold a password
        raise DomainException('The request must be {"tool": ..., "options": {...}, "files": [...]}.',
                              "invalid_request") from None


@router.post("/jobs", status_code=202)
async def run(caller: WebCaller, request: Request, response: Response):
    _no_store(response)
    asked = await _run_request(request)
    job = await start_run(caller, asked)
    logger.info(f"[web] {job.id[:8]} {job.tool} started, {len(asked.files)} file(s)")
    return job_view(job)


@router.get("/jobs/{job_id}")
async def job(job_id: str, caller: WebCaller, response: Response,
              wait: Annotated[float, Query(ge=0)] = 0):
    _no_store(response)
    jobs = get_jobs()
    found = jobs.get(job_id, caller.owner)
    await found.wait(min(wait, jobs.settings.wait_sec))
    return job_view(found)


@router.delete("/jobs/{job_id}")
async def cancel(job_id: str, caller: WebCaller, response: Response):
    _no_store(response)
    jobs = get_jobs()
    found = jobs.get(job_id, caller.owner)
    await jobs.cancel(found)
    return job_view(found)
