"""Running a tool for the web app.

A run is a job (src/domain/jobs.py) from the start: the request is answered as soon as the run is
accepted or refused, and the page asks for the result with the job id. The jobs are the same ones
`job_status` and `job_list` show, under the same limits per person.

The run goes through MCP Gate's tool policy like a direct call of the tool
(`ToolPolicy.run_call`): approval, access rules, scope and quotas are checked before it starts, and
the call is reported with the outcome and duration of the whole run.

Files are given by `file_id` only (upload them first); a web run never fetches a URL.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastmcp.exceptions import ValidationError as InvalidArguments
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.api.web.caller import Caller
from src.auth.tool_policy import listed_tools, run_tool_call
from src.domain.convert import pdfops
from src.domain.convert.limiter import ServerBusyError
from src.domain.convert.types import ConversionFailedError
from src.domain.exceptions import DomainException
from src.domain.files import NewFile, get_runtime, keep_results
from src.domain.jobs import COMPLETED, FAILED, Job, get_jobs
from src.domain.operations import Arity, Operation, OpResult, execute, list_operations
from src.domain.operations.sources import UnknownFileError, input_source
from src.fastmcp_tools.file_inputs import MAX_FILES_PER_CALL, FileInput, item_sources
from src.fastmcp_tools.operation_tool import KeptResult, output_mime
from src.log import get_api_logger

logger = get_api_logger()


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str
    options: dict[str, Any] = Field(default_factory=dict)
    files: list[str] = Field(default_factory=list)


class InvalidRunError(DomainException, InvalidArguments):
    """Options or files the tool does not take. Also FastMCP's error for bad arguments, so MCP Gate
    records it as it does for an MCP call."""


def file_operations() -> dict[str, Operation]:
    """The tools the web app offers: every operation that works on a file."""
    return {op.name: op for op in list_operations() if op.arity is not Arity.NONE_TO_REPORT}


def _file_count(op: Operation) -> tuple[int, int]:
    return (op.min_inputs, MAX_FILES_PER_CALL) if op.arity.inputs == "many" else (1, 1)


async def list_tools(caller: Caller) -> list[dict[str, Any]]:
    """The file tools this caller may see. `needs_scope`: shown, but a run is refused until the
    token has that scope."""
    ops = file_operations()
    with caller.active():
        listed = await listed_tools(ops)
    out = []
    for name, needs_scope in listed.items():
        op = ops[name]
        least, most = _file_count(op)
        described = op.describe()
        out.append({
            "name": name, "title": op.title, "arity": described["arity"],
            "min_files": least, "max_files": most,
            "input_formats": described["input_formats"],
            "output_formats": described["output_formats"],
            "options": described["args_schema"], "needs_scope": needs_scope,
        })
    return out


def _check_options(op: Operation, options: dict[str, Any]) -> BaseModel:
    try:
        return op.parse_args(options)
    except ValidationError as e:
        # The fields and what is wrong with them, never the values (one may be a password).
        problems = [{"option": ".".join(str(p) for p in err["loc"]), "problem": err["msg"]}
                    for err in e.errors(include_url=False, include_context=False, include_input=False)]
        raise InvalidRunError("Some options are not valid for this tool.", "invalid_options",
                              {"problems": problems}) from None


def _sources(op: Operation, file_ids: list[str], owner: str) -> list:
    least, most = _file_count(op)
    if not least <= len(file_ids) <= most:
        wanted = f"{least}" if least == most else f"{least} to {most}"
        raise InvalidRunError(f"This tool takes {wanted} file(s); the request has {len(file_ids)}.",
                              "wrong_file_count", {"min_files": least, "max_files": most})
    store = get_runtime().store
    for file_id in file_ids:
        if store.get(file_id, owner) is None:
            raise UnknownFileError(file_id)
    if op.arity.inputs == "many":
        return item_sources([FileInput(file_id=f) for f in file_ids], owner, op.detect_input_format)
    return [input_source(owner=owner, file_id=file_ids[0], detect=op.detect_input_format)]


async def _keep(job: Job, result: OpResult) -> KeptResult:
    """Keep the result files; the same record as for an MCP job, so job_status can show it too."""
    runtime = get_runtime()
    new = [NewFile(data=f.data, name=f"{f.name}.{f.fmt}", mime=output_mime(f.fmt))
           for f in result.files]
    kept = await asyncio.to_thread(keep_results, runtime.store, runtime.signer, job.owner, new)
    return KeptResult(summary=result.summary, report=result.report, notices=result.notices, kept=kept,
                      pages=[await page_count(f.fmt, f.data) for f in result.files],
                      outputs=[(f.fmt, f.name, len(f.data)) for f in result.files])


async def start_run(caller: Caller, asked: RunRequest) -> Job:
    """Start a run and return its job once it is accepted; raises the refusal otherwise (a refused
    run leaves no job behind)."""
    accepted = asyncio.Event()

    async def work(job: Job) -> OpResult:
        async def run() -> OpResult:
            op = file_operations()[asked.tool]
            args = _check_options(op, asked.options)
            sources = _sources(op, asked.files, caller.owner)
            accepted.set()
            return await execute(op, args, sources, notify=job.say)
        return await run_tool_call(asked.tool, run)

    if asked.tool not in file_operations():
        raise unavailable(asked.tool)
    jobs = get_jobs()
    with caller.active():
        job = jobs.submit(caller.owner, asked.tool, work, _keep)
    jobs.detach(job)  # nobody waits for the result in this request
    waiting = asyncio.create_task(accepted.wait())
    try:
        await asyncio.wait({waiting, job.task}, return_when=asyncio.FIRST_COMPLETED)
    except BaseException:  # the page left before it got the job id: nobody can reach the job
        job.task.cancel()
        jobs.discard(job)
        raise
    finally:
        waiting.cancel()
    if accepted.is_set():
        return job
    jobs.discard(job)
    if job.error is None:  # cancelled before it began: the server is shutting down
        raise ServerBusyError("The server is stopping", 30)
    raise job.error.with_traceback(None)


def unavailable(tool: str) -> DomainException:
    """The one answer for a tool that does not exist and one the caller may not know about."""
    return DomainException("This tool is not available on this server.", "tool_not_available")


async def page_count(fmt: str | None, data: bytes) -> int | None:
    """The pages of a PDF; None for another format, and for a PDF that cannot be opened (damaged, or
    it needs a password): the tool that gets it says what is wrong."""
    if fmt != "pdf":
        return None
    try:
        return await pdfops.page_count(data)
    except ConversionFailedError:
        return None


def file_view(file_id: str, name: str, fmt: str | None, mime: str, size: int,
              expires_at: float, pages: int | None) -> dict[str, Any]:
    return {"file_id": file_id, "name": name, "format": fmt, "mime": mime, "size": size, "pages": pages,
            "expires_at": int(expires_at), "download": f"/api/web/files/{file_id}/content"}


def job_view(job: Job) -> dict[str, Any]:
    """A job as the page sees it: state and progress, then `result` or `error`."""
    view = job.describe()
    if job.state == COMPLETED and isinstance(job.kept, KeptResult):
        kept = job.kept
        view["result"] = {
            "summary": kept.summary, "report": kept.report, "notices": kept.notices,
            "files": [file_view(k.meta.file_id, k.meta.name, fmt, k.meta.mime, k.meta.size,
                                k.meta.expires_at, pages)
                      for k, (fmt, _, _), pages in zip(kept.kept, kept.outputs, kept.pages)],
        }
    elif job.state == FAILED:
        view["error"] = _error_view(job.error)
    return view


def _error_view(error: BaseException | None) -> dict[str, Any]:
    if isinstance(error, DomainException):
        return {"code": error.error_code.lower(), "message": error.message}
    # Not one of ours: its text may hold paths or library internals. The log has it.
    logger.error(f"[web] a run failed unexpectedly: {type(error).__name__}: {error}")
    return {"code": "internal_error",
            "message": "The conversion failed for an unexpected reason. The server's log has the details."}
