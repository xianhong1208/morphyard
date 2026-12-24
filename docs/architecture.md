# Morphyard architecture

This document describes how Morphyard is built: the module layout, the conversion engines and the fidelity model that selects between them, the input/output contract that MCP tools expose, format detection, conversion planning, the test layers, and the limits that follow from these choices. For installation see the [README](../README.md); for settings, [configuration.md](configuration.md).

## Module layout

```
src/
├── domain/convert/
│   ├── types.py            Format identifiers, four-layer detection, exceptions
│   ├── registry.py         Route table and conversion planning (the capability boundary)
│   ├── service.py          base64 input → planned path → output
│   ├── pdfops.py           PDF-only operations (split / extract / rotate / encrypt / images)
│   ├── pdf_secure.py       pikepdf: compress / protect + permissions / unlock / metadata
│   ├── pdf_pages.py        merge / delete / reorder / watermark / page numbers
│   ├── pdf_images.py       PDF pages → images, images → PDF
│   └── engines/
│       ├── base.py           Engine interface, subprocess execution with timeout, temporary workspace
│       ├── discovery.py      Cross-platform executable lookup (PATH plus known install locations)
│       ├── libreoffice.py    Office ↔ PDF, layout fidelity
│       ├── pandoc.py         Text formats, structural fidelity
│       ├── firecrawl_engine.py  Document → Markdown (firecrawl-anydoc)
│       ├── ocr.py            Image / scanned PDF → text (Tesseract)
│       ├── image.py          Image ↔ image (Pillow)
│       └── text.py           JSON / XML / TSV → Markdown
├── domain/operations/      Operations registry: one entry per tool (arguments, arity, formats, the work)
│   ├── base.py               Operation, Arity, Artifact, OpResult, execute(), get_operation(), list_operations()
│   ├── convert_ops.py        list_supported_conversions / inspect_document / convert_document / extract_text
│   ├── pdf_basic_ops.py      pdf_extract_pages / pdf_split / pdf_rotate
│   ├── pdf_secure_ops.py     pdf_compress / pdf_protect / pdf_unlock / pdf_metadata / pdf_strip_metadata
│   ├── pdf_page_ops.py       pdf_merge / pdf_delete_pages / pdf_reorder_pages / pdf_watermark / pdf_page_numbers
│   ├── pdf_image_ops.py      pdf_to_images / images_to_pdf
│   ├── pdf_ocr_ops.py        pdf_ocr (OCRmyPDF, domain/convert/pdf_ocr.py)
│   └── sources.py            Lazy input sources: file_content (base64 / text), a stored file_id (owner-checked) or a url
├── domain/fetch/            URL inputs (#35)
│   ├── policy.py             Which addresses may be reached: public only, allow/deny lists, IPv6-embedded IPv4
│   └── fetcher.py            Guarded fetch: pinned connection (resolve once, connect to the checked IP), manual redirects, size/time caps, own links from the store
├── domain/files/
│   ├── store.py            ResultStore interface + LocalStore (per-owner dirs, TTL, caps, sweep)
│   ├── links.py            HMAC-signed expiring download and upload links, signing key, key/store reconciliation
│   ├── results.py          keep_results(): store a result's files all-or-nothing and sign their links
│   └── uploads.py          pending single-use uploads (in memory) for create_upload
├── api/router/files.py     GET/HEAD /files/<id>/<name>?exp&sig (signature-only, same 404 for every refusal)
├── api/router/uploads.py   PUT /uploads/<id>?exp&max&sig (signature-only, size cap on the stream, owner quota)
├── api/router/web.py       /api/web: the web app's endpoints (tools, upload, run, download)
├── api/router/web_pages.py /, /tools/<tool>, /assets: the web app's pages (static/web, built from frontend/)
├── api/router/web_session.py  /api/web/session and /sign-in: signing in and out
├── api/web/
│   ├── caller.py           Who is calling: a session, a bearer token, or a browser id cookie while sign-in is off
│   ├── sign_in.py          Sessions: MCP Gate's sign-in page or a pasted token
│   ├── gate_client.py      Morphyard as an OAuth client of MCP Gate (registration, code flow, renewal)
│   └── runs.py             A tool run as a job, through the tool policy
├── auth/                   OAuth 2.1 resource-server wiring (JWKS verification, revocation feed); mcp_key.py: a fixed key for /mcp without MCP Gate
└── fastmcp_tools/          MCP tool layer: thin wrappers over the operations
    ├── operation_tool.py      add_operation_tool(): signature from the operation's model, inputs, reply shape and delivery
    ├── morphyard_tools.py     register_morphyard_tools(); conversion and basic PDF tools
    ├── pdf_secure_tools.py    pdf_compress / pdf_protect / pdf_unlock / pdf_metadata / pdf_strip_metadata
    ├── pdf_page_tools.py      pdf_merge / pdf_delete_pages / pdf_reorder_pages / pdf_watermark / pdf_page_numbers
    ├── pdf_image_tools.py     pdf_to_images / images_to_pdf
    ├── pdf_ocr_tools.py       pdf_ocr
    ├── file_inputs.py         FileInput and the `files` parameter (pdf_merge, images_to_pdf)
    └── upload_tools.py        store_file / create_upload
```

Dependencies point strictly downward. The tool layer never touches engines; it resolves the uploaded file(s) through `service.py` and runs an operation from the registry (see [Operations registry](#operations-registry)). `registry.py` is the single place that declares what the service can do: every route the capability matrix advertises is a row in its table, and `plan_conversion()` consults nothing else.

## Engines

Six engines, each with a fixed fidelity level. Fidelity is not a descriptive label: `plan_conversion()` uses it to decide whether a multi-hop path is acceptable (see [Conversion planning](#conversion-planning)).

| Engine | Fidelity | Preserves | Used for |
|---|---|---|---|
| LibreOffice | `high` | Layout, fonts, positions | Office ↔ PDF; any conversion that must "look the same" |
| Pillow | `high` | Pixels | Image format conversion, resizing, compression |
| Pandoc | `structural` | Heading hierarchy, lists, table structure | Semantic conversion between Markdown / HTML / Word / PPTX |
| firecrawl | `lossy` | Text and tables only | Extracting PDF, Excel, PowerPoint and EPUB content for a model to read |
| Tesseract | `lossy` | Text only | OCR of images and scanned PDFs |
| TextEngine | `lossy` | Raw text | Lightweight wrapping of JSON / XML / TSV |
| images-to-pdf | `high` | Pixels (JPEGs byte for byte) | One image (every page of a TIFF) → PDF, a page per image; also behind the `images_to_pdf` tool (`pdf_images.py`) |

**Untrusted documents and LibreOffice.** LibreOffice loads what a document links to while opening it, so `libreoffice.py` writes a `registrymodifications.xcu` into each conversion's fresh profile: `BlockUntrustedRefererLinks` on (no trusted locations are configured), every HTTP/HTTPS/FTP request routed to the unreachable proxy `proxy.invalid` (and the same as `*_proxy` in soffice's environment, with `no_proxy` removed), link updates off, macros off. The block is not honoured everywhere: Calc and Impress load ODF images linked by path, and the RTF importer reads `INCLUDEPICTURE` files. `external_refs.py` therefore removes outside references before soffice runs, chosen by content because soffice detects the type itself (an ODP named `.pptx` is opened as ODP): every zip has its `.rels` parts rebuilt without external non-hyperlink relationships and its XML parts cut free of `xlink:href` / `xml:base` / `form:image-data` values that do not resolve inside the package (byte-level cuts, because ODF formulas use namespace prefixes inside attribute values that a re-serialiser would drop); anything with `\fldinst` has its linking field instructions emptied. Binary `doc` / `xls` / `ppt` cannot be rewritten; the profile's block is what stops their links, verified with linked images in each. A package that cannot be parsed is refused, since LibreOffice repairs zips and reads XML this parser rejects. `tests/test_libreoffice_isolation.py` holds the probes.

**LibreOffice profiles do not pile up.** A profile cannot be shared by two soffice processes, so every conversion creates its own with `mkdtemp` (`lo_profile_<pid>_<random>`, mode 0700, in the temp directory) and deletes it in a `finally`, whether the conversion succeeded, failed, timed out or was cancelled. Before the profile goes, the engine makes sure nothing still runs with it: `_run_command` starts each engine in its own process group and kills the whole group on a timeout or a cancelled request (`soffice` is a shell script that starts `oosplash`, which starts `soffice.bin`), and the profile's teardown kills any process whose command line names it. soffice's own temp files (`lu….tmp`, left behind when it is killed) go into the profile too, through `TMPDIR`. At startup the app sweeps leftovers from crashes or versions before 1.2.2 (`sweep_stale_profiles`): a `lo_profile_*` directory is removed only if it is a real directory owned by the server's user, untouched for an hour, not locked (each conversion holds an `flock` on a file in its profile, released by the kernel when the holder dies) and not named on any running process's command line, so other workers and other servers sharing the temp directory keep theirs. `tests/test_libreoffice_profiles.py` covers it.

Engine availability is probed once at startup. A missing `pandoc` or `soffice` does not prevent the server from starting; it removes the corresponding routes from the capability matrix. `discovery.py` looks beyond `PATH` because on Windows LibreOffice, Tesseract and Pandoc install to fixed directories that are not added to `PATH`; without this layer four of the six engines report as unavailable on a machine where they are installed.

### Why firecrawl-anydoc replaced MarkItDown

The document → Markdown slot originally used Microsoft MarkItDown. It was replaced by [firecrawl-anydoc](https://pypi.org/project/firecrawl-anydoc/) (Rust, MIT) after measurement:

| Format | Speed | Quality |
|---|---|---|
| docx | 22× faster | firecrawl keeps `> blockquote` and `[^1]` footnote syntax; MarkItDown loses both |
| xlsx | 86× faster | Equivalent |
| pptx | 17× faster | firecrawl keeps `**bold**`; MarkItDown flattens to plain text |
| epub | 17× faster | MarkItDown injects metadata noise such as `**Language:** C` |
| pdf | 2× faster | Equivalent |

The dependency footprint differs more than the speed: `markitdown[all]` pulls in 411 MB (including onnxruntime, torch and youtube-transcript-api) and pins the Python version because onnxruntime only ships wheels up to cp313. `firecrawl-anydoc` is an abi3 wheel; the virtual environment shrank from 411 MB to 144 MB.

### Intermediate-format choices

- **`epub → md` is routed through firecrawl explicitly.** Pandoc's EPUB reader emits internal anchors such as `<span id="ch001.xhtml">`, which are pure noise for a model.
- **`docx → md` and `odt → md` stay on Pandoc.** Its output is equally clean, and because the route is `structural` (reversible) rather than `lossy`, it is a better intermediate for multi-hop paths.
- **firecrawl does not process images.** Images always go to Tesseract.

### Scanned-PDF fallback

When firecrawl meets a PDF without a text layer it raises `UnsupportedError: ... OCR is required`. The service catches this and hands the file to the OCR engine: `pdftoppm` rasterises pages to PNG at 150 DPI (`RASTER_DPI`), Tesseract recognises each page (see below), and output stops at `MAX_OCR_PAGES = 30` with an explicit truncation notice in the returned text.

### How a page is read

Scanned pages and images go through the same steps (`_recognize` in `engines/ocr.py`):

1. Tesseract reads the page as one column (`--psm 4`), straight across, which keeps the rows of tables and forms together.
2. The word positions from that run show whether the page has text in columns: at least three lines split by a wide gap, with pieces at least 8 word heights wide. Table cells are narrower.
3. Only a page with text in columns is read again with Tesseract's automatic layout (`--psm 3`), which follows the columns.

Neither mode works for every page. Automatic layout drops or reorders the cells of tables without lines; one-column mode mixes the columns of an article. `pdf_ocr` always uses one-column mode, because there the text lies over the image and its order matters less.

## Input / output contract

### Input

Every tool accepts the same three optional parameters:

```python
file_content: Optional[str]   # base64; hosts that manage uploads inject this
file_name:    Optional[str]   # primary input to format detection
mime_type:    Optional[str]
```

The names are part of the public contract and must not change. Hosts that inject uploaded files match on these exact names.

Every tool that takes a file also accepts `file_id: Optional[str]` after these three: a file in the store (a result an earlier call returned), read through the same lazy input sources (`src/domain/operations/sources.py`) and held to the same size limit and format detection. One of `file_content` / `file_id` must be given, not both; an empty string counts as absent, because a host that injects an upload blanks the parameter the model put the reference in. A `file_id` is owner-checked against the caller (the token's `sub`; `anonymous` without auth), and an unknown, expired or foreign id all raise the same `file_not_found` error. `pdf_merge` and `images_to_pdf` take `files`, a list of `FileInput` items (`file_content` + `file_name`, or `file_id`; `src/fastmcp_tools/file_inputs.py`), checked item by item before anything is read; errors name the item. A host that injects one upload per call stores each upload with `store_file` and passes the `file_id`s.

After `file_id` comes `url: Optional[str]` (#35): an http(s) address, fetched by `src/domain/fetch/` when `execute()` resolves the input (a source may be async). Only one of `file_content` / `file_id` / `url` may be given. The fetch goes through `PinnedBackend`, an `httpcore.AsyncNetworkBackend` whose `connect_tcp` resolves the host once, judges every address with `AddressPolicy` and connects to the judged IP literal (TLS keeps the host name for SNI and certificate checks), so a second DNS answer is never used. Redirects are followed by hand and every hop goes through the same checks. The body is read with httpcore (no automatic decoding) and gzip/deflate are decoded in steps bounded by the size left under `MAX_INPUT_MB`. A URL on this server's own `/files/` path is read from the store after its signature check. The fetch runs inside the job before the operation takes a conversion slot, so a slow server holds no slot.

### Output

File-producing tools return `[summary text, File(...)]`, where `File` comes from `fastmcp.utilities.types`. On the wire the `File` is serialised as an MCP `EmbeddedResource`: the bytes are base64 in `block.resource.blob`, not in `block.data` (that field is used only by `ImageContent`).

Since 1.4 the result files also go into the store (`keep_results`, all or nothing) and the reply is shaped by `files.result_delivery` (`operation_tool.deliver_files`):

| Mode | Reply |
|---|---|
| `inline` | `[summary, File, …]` — exactly 1.3; nothing stored |
| `auto` (default) | `[summary + links, File (only those ≤ inline_max_mb), …, ResourceLink, …]` |
| `both` | `[summary + links, File, …, ResourceLink, …]` |
| `link` | `[summary + links, ResourceLink, …]` |

The `File` blocks are the 1.3 blocks byte for byte and come first, so a host that turns an inline file into an artifact sees what it always saw; the `ResourceLink`s follow. "links" is a text block appended to the summary: per file the name, size, `file_id` and signed URL (marked "link only" when the file is not inline), the expiry, and a hint to pass the `file_id` on — the URL has to be in the text because Claude Code ignores `resource_link`. A full store raises a tool error naming the limit and the retry time. Without a store runtime (tests that register tools alone) the reply is the `inline` one. Report tools and answers without a file are unchanged, and the tools' `outputSchema`s are unchanged (file tools still declare none).

Tools that return a list must be declared with `@mcp.tool(output_schema=None)`. FastMCP otherwise derives an `outputSchema` from the `-> list` annotation and demands structured output, and clients receive `Output validation error: outputSchema defined but no structured output returned`. The tool functions themselves return normally; the error only appears when a real MCP client calls the server, which is why `scripts/mcp_smoke.py` exists. `add_operation_tool()` declares it for every tool whose reply is a list.

### Hosts that inject uploaded files (artifact injection)

Some MCP hosts manage file uploads on the user's behalf. The model receives a placeholder reference such as `[Uploaded Artifact: "report.docx"]`, and a host-side plugin resolves that reference to bytes before the tool is called. Morphyard is written to survive the injection behaviour observed in such hosts, which is not intuitive:

1. **Matching is by parameter value, not parameter name.** The host scans every string parameter for an upload reference. When it finds one it writes the base64 into `file_content` (overwriting any existing value), fills `file_name` with the original name only if `file_name` is not already set, and blanks the parameter that held the reference (unless that parameter was `file_content` itself).
2. **`mime_type` is never injected on the MCP path.** Format detection therefore depends on `file_name` in practice, which is why `detect_format()` tries the extension before the MIME type. The parameter is kept for REST callers.
3. **Non-string parameters are skipped.** A `list[str]` parameter can never receive a file, so a multi-file tool such as `pdf_merge` cannot be expressed under this contract.
4. **The parameter holding the reference is blanked.** The consequences depend on where the model put the reference:

   | Model puts the reference in | Result |
   |---|---|
   | `file_content` | Not blanked; `file_name` is filled with the original name. Correct. |
   | `file_name` | `file_name` is already set, so the original name is not applied; then `file_name` is blanked to `""`. |

   The second case was observed in production logs (`Artifact resolved: (unnamed) → format=pptx`) and produced two symptoms: the first call failed because no format could be detected (the model retried with `mime_type` and succeeded, wasting one round trip), and the returned file lost its original name.

Two defences address this:

- `detect_format()` inspects the container so that recognition no longer depends on the file name (next section).
- The `file_content` parameter description explicitly invites the model to place the upload reference there, and the `file_name` description says not to. The wording of these descriptions determines whether the service works under such a host.

## Format detection

`detect_format()` in `types.py` applies four layers in order:

```
extension → MIME type → container inspection → magic bytes
```

The first two layers exist for the common case. The last two exist for the case where no file name is available. The third layer is decisive, because magic bytes alone cannot separate the Office families: `docx`, `xlsx`, `pptx`, `odt`, `ods`, `odp` and `epub` all begin with `PK\x03\x04`, and `doc`, `xls` and `ppt` all begin with `\xd0\xcf\x11\xe0`. Opening the container resolves the ambiguity.

- **ZIP-based formats.** ODF and EPUB contain a `mimetype` entry whose content is the full MIME string. OOXML is identified by its directory prefix (`word/`, `xl/`, `ppt/`). `zipfile` reads only the central directory and decompresses nothing, so the cost is negligible.
- **OLE2-based formats.** The format is identified by stream names in the OLE2 directory: `WordDocument`, `Workbook`, `PowerPoint Document` (stored as UTF-16LE; real generators vary, e.g. `Workbook` / `WORKBOOK` / `Book`). The directory cannot be found by scanning the start of the file, because OLE2 places it anywhere; LibreOffice writes the directory at the end of `.ppt` files (in one measured file of 499,200 bytes the directory started at offset 498,560). The location is computed from the header: offset `0x1E` holds the sector size as a power of two, offset `0x30` holds the first directory sector number.

Measured result: sixteen formats are recognised correctly with neither `file_name` nor `mime_type` supplied (16/16).

`_EXT_ALIASES` maps extension variants (`.docm`, `.xlsm`, `.pptm`, `.ppsx`) onto their base format; each alias in the table has been verified against real files.

## Tools

| Tool | Purpose | Returns |
|---|---|---|
| `convert_document` | Primary conversion to a target format | File |
| `extract_text` | Extract content as Markdown for the model to read | Text |
| `inspect_document` | Format, size, page count, reachable targets | Text |
| `list_supported_conversions` | Capability matrix (installed engines only) | Text |
| `pdf_extract_pages` | Pick or reorder pages | File |
| `pdf_split` | Split into several files | Files |
| `pdf_rotate` | Rotate selected pages | File |
| `pdf_protect` | AES-256: open password and/or permissions under an owner password | File |
| `pdf_unlock` | Remove the password and permissions, given the password | File |
| `pdf_compress` | Make a PDF smaller (`lossless` / `balanced` / `small`) | File |
| `pdf_metadata` | Info, XMP, version, pages, encryption, scripts, attachments | Text |
| `pdf_strip_metadata` | Remove metadata (and optionally scripts / attachments) | File |

`convert_document` returns a file; `extract_text` returns text. The guidance that tells a model which to choose lives in `config/instructions.md`.

## Operations registry

Every tool is backed by one `Operation` in `src/domain/operations/`, and the registry is the single source of truth for what a tool takes and does:

| Field | Meaning |
|---|---|
| `name` | The tool name (and the pipeline step name) |
| `args_model` | Pydantic model of the tool's own arguments: names, types, defaults, descriptions. The input file parameters are not in it |
| `arity` | `many_to_one` (`pdf_merge`), `one_to_one` (most), `one_to_many` (`pdf_split`), `one_to_report` (`inspect_document`, `extract_text`, `pdf_metadata`), `none_to_report` (`list_supported_conversions`); `arity.produces_files` is false for the report kinds |
| `input_formats` / `output_formats` | Accepted and produced formats (`None` = any detectable input / chosen by the arguments, as for `convert_document`) |
| `prepare` | Checks of the arguments alone, run before any input is read (a bad option is answered at once, even when the server is busy, and a pipeline checks every step with it before running) |
| `outputs_for` | Optional: the formats produced for given arguments, when `output_formats` depends on them (`convert_document`: the target format); used by the pipeline's format check |
| `min_inputs` | The fewest files a `many_to_one` operation takes (`pdf_merge`: 2) |
| `run` | `OpCall` (resolved `Artifact`s, validated arguments, what `prepare` built, a `notify` callback) → `OpResult` (summary, `OutputFile`s, or a report) |

`execute(op, args, sources, notify=None)` is the one path that runs an operation: start message → `prepare` → each input resolved and format-checked in turn (`sources` are callables, so where the bytes come from is the caller's business) → `run`. An input of the wrong format, or a request the operation declines with a plain answer, raises `OperationRefused`. Operations take the conversion slot themselves, around the engine work only. `get_operation(name)`, `list_operations()` and `Operation.describe()` let callers introspect it; `Operation.parse_args()` validates an argument dict (unknown arguments are refused).

The MCP tools are built from it by `add_operation_tool()`: the tool's parameters are generated from `args_model`, with the input parameters (the `file_content` triple, or `pdf_merge`'s `files`) inserted where each tool has always had them; a call resolves the inputs, runs `execute()` and shapes the reply the way that tool always replied (`[summary, file, ...]`; plain text for the `pdf_secure` tools when there is no file; the report for report tools; a refusal as `[message]`, plain text or `{"error": message}`). `tests/test_tool_contract.py` compares the whole tool list, parameter order included, with `tests/fixtures/mcp_tools.json`.

## Jobs

`src/domain/jobs.py` (issue #34) runs every operation that takes a conversion slot as a job: a task of its own in a process-wide `JobRegistry`, owned by the caller's `sub`. `operation_tool.run_as_job()` submits it and waits up to `jobs.wait_sec`; a job that finishes in time goes through the same `Reply.success` as before and is discarded, so a quick call is unchanged. Otherwise the registry is told the caller left (`detach`), the tool answers with a handle, and when the job ends its result is kept (`KeptResult`: files in the store, text in memory) for `job_status`, which rebuilds the reply under the delivery mode. A failed job keeps its exception and `job_status` raises it again.

- **Slots:** the job's task runs inside `limiter.waiting_as_job(job)`, so `conversion_slot()` waits without the queue timeout (`acquire(timeout=None)`) and tells the job when it starts waiting and when it gets its slot (`queued` / `running`, `position_of()` for the queue place). The queue's length limit still refuses at once.
- **Progress:** each operation message (`OpCall.say`) and each queue/start step is an `Event` on the job; a waiting call (the original or `job_status`) passes new events on as `notifications/progress` (`Context.report_progress`, a no-op without a progressToken) and, for `convert_document`, as log messages as before.
- **Cancel:** `task.cancel()`; `CliEngine._run_command` kills the engine's process group on cancellation, and the `async with conversion_slot()` releases the slot. Work in a thread (pikepdf, Pillow, pypdf) cannot be interrupted: it finishes in the background and its result is dropped.
- **Limits:** per owner and in all at submission, `max_sec` with `asyncio.timeout` around the whole job; finished jobs are pruned lazily after `keep_sec` (the file TTL). In memory only: a restart loses jobs.

## Web pages

`frontend/` is a React app built with Vite into `static/web`, which is committed and served by `src/api/router/web_pages.py`; the Docker image needs no Node. CI fails when the committed build is not what the sources build to.

- **One document for every address.** The script shows the page of the address. `/` and `/tools/<tool>` are the app's; `/about` is the service page.
- **What the server knows is not repeated.** Which tools a person may use, the formats and the limits come from `GET /api/web/tools`. `frontend/src/tools.js` adds the address, the map line and the form of each tool.
- **The trip** (`frontend/src/trip.js`) holds the files the next tool gets and the steps that led to them. Going back to an earlier step keeps the later ones until a tool runs from there. It is a pure function, tested without a browser. It lives in the page's memory: a reload starts over.
- **Page ranges** (`frontend/src/pages.js`) are checked before a run, so the page can say what is wrong next to the field. `tests/fixtures/page_ranges.json` holds the cases both this and the server's parsers must answer alike.
- **Texts** are in `frontend/src/locales/`. The page shows its own words for the server's error and notice codes. Tests check that both languages have the same keys and that every error code in `src/` has a text.
- **Nothing from other servers.** The Latin font is part of the build, Chinese uses the system's fonts, and the Content-Security-Policy allows this server only, with no inline script or style.

## Web API

`/api/web` (`src/api/router/web.py`) is what the web app's pages call. It runs the same operations as the MCP tools and shares their store, jobs and limits.

- **Caller** (`src/api/web/caller.py`). With sign-in on, the token of the session or of the `Authorization` header goes through the same verifier as `/mcp` and the owner is its `sub`. With it off, the owner is the hash of a random id in an HttpOnly, SameSite=Strict cookie. A request that changes something and carries no bearer token needs the header `X-Morphyard-Web: 1`, which another site cannot send without a CORS preflight.
- **Sign-in** (`src/api/web/sign_in.py`, `gate_client.py`). The server runs the authorization code flow with PKCE as a confidential client that it registered itself (RFC 7591) and keeps the tokens in memory; the browser holds a random session id. The `state` is tied to the browser with a cookie, which is Lax because MCP Gate's redirect comes from another site. MCP Gate is asked for the authorization page once before the browser is sent there, so an unknown client is registered again and an unapproved one is explained in the app. One renewal runs at a time per session and is shielded from a closed connection, because MCP Gate treats a second use of a refresh token as theft.
- **Run** (`src/api/web/runs.py`). `POST /api/web/jobs` starts a job and answers once it is accepted (202) or refused. Inside the job, `ToolPolicy.run_call()` passes the run through the two MCP Gate middleware that `tools/call` uses, so there is one set of checks, and the report has the duration and outcome of the whole run. Options and files are checked after the policy; a refused run leaves no job. The result is a `KeptResult`, so `job_status` shows web jobs too.
- **Notices.** `OpResult.notices` holds codes for what the person should know about a result (such as `layout_reflowed` or `already_small`). The MCP summary says the same in words written for a model.
- **Errors** are `{"error": code, "message": ...}`; the pages go by the code. Option values are never repeated in an answer or a log line. An exception that is not a `DomainException` is answered as `internal_error` and its text goes to the log only.
- **Conversions.** `registry.conversion_targets()` lists what `convert_document` can produce from each format, multi-hop paths included, with one breadth-first walk per format.

## Pipelines

`src/domain/operations/pipeline.py` (issue #37) runs several operations in a row; `src/fastmcp_tools/pipeline_tool.py` is the `pipeline` MCP tool around it.

- **Plan first.** `plan(steps, input_count)` checks the whole pipeline before any input is read: 1–10 steps; each `tool` is a registered operation whose arity produces files; no file parameter in `args`; `args` through `Operation.parse_args()` and `prepare`; file counts simulated through the arities (`count` known or "several" after a `one_to_many`) against `min_inputs`; formats simulated through `output_formats` / `outputs_for` against the next step's `input_formats` (unknown before the first step). Every refusal is a `PipelineError` (`pipeline_invalid`) naming the step.
- **Run.** `run(planned, sources)` keeps the current files in memory as `Artifact`s: a `one_to_one` or `one_to_many` step calls `execute()` once per file, a `many_to_one` step once on all. The first step reads the pipeline's input sources (the usual lazy `InputSource`s, owner-checked). A failure re-raises the `DomainException` with `Step k of n (tool) failed: …` in front (an `OperationRefused` becomes a `PipelineError`, `pipeline_step_failed`); more than 200 files between steps stops it. The last step's files become the result, zipped when asked or above 10.
- **Job.** The tool plans and checks the input parameters, then hands `run()` to `operation_tool.run_work_as_job()`, so the whole pipeline is one job with the usual wait, handle, owner and cancel rules. Progress: `Job.set_progress(done, total, message)` stamps every later event with `done`/`total`, and `progress_forwarder` sends those as `progress`/`total` (events in between get a hair more, so the value always increases); other jobs keep the event count as before. Each operation takes its conversion slot itself, so the slot is free between steps.

## Conversion planning

`registry.plan_conversion(src, dst, prefer_fidelity)` is the decision core. It searches the route graph for paths of up to `MAX_HOPS = 3` engine invocations and ranks candidates by:

1. **Quality**: the fidelity of the weakest hop (a path is only as good as its worst step).
2. **Hop count**: fewer is better.
3. **Intermediate-format preference**: `PIVOT_FORMATS` ranks intermediates by measured suitability. `md → docx → pdf` and `md → html → pdf` score identically on the first two criteria, but LibreOffice's HTML import handles tables and layout far worse than its DOCX import, so `docx` is preferred.

### Quality floor

Two rules govern lossy paths:

1. **Direct paths have no floor.** When the caller asks for `pdf → md`, a lossy result is what was requested. The floor constrains only multi-hop paths that the planner composed on its own; without this exception `extract_text` would stop working.
2. **Multi-hop paths must be at least `structural` when `prefer_fidelity` is set.** This rejects every path that silently passes through content extraction. The tool layer maps `allow_quality_loss` to `prefer_fidelity=not allow_quality_loss`.

`allow_quality_loss` defaults to `true` at the tool layer. The original default was the opposite (reject lossy paths so the user never receives a file that "succeeded" but contains only text), and was reversed after observation: a rejected `pdf → docx` led the model to detour through `pdf → md` and then guess `md → docx` parameters eight times over 2.5 minutes, reaching the same result the direct plan would have produced. The floor did not prevent the outcome; it only made it expensive. The current behaviour is "convert, and say clearly what was lost": every lossy hop is annotated in `Route.note`, `_fidelity_warning()` turns the annotations into a warning for the model, and the model relays it to the user. `allow_quality_loss=false` remains available for callers who state that layout must not be lost.

When the floor rejects a path, the error message names the lossy hop and the escape hatch (`allow_quality_loss=true`) instead of reporting a bare failure.

### Example plans

Plans computed with `allow_quality_loss=false` (`prefer_fidelity=True`):

| Request | Plan | Notes |
|---|---|---|
| `md → pdf` | `md →(pandoc)→ docx →(soffice)→ pdf` | `docx` chosen over `html` as intermediate (see pivot preference) |
| `md → pptx` | `md →(pandoc)→ pptx` | Pandoc direct; one slide per H2 |
| `xlsx → docx` | `xlsx →(soffice)→ html →(pandoc)→ docx` | |
| `csv → pdf` | `csv →(soffice)→ xlsx →(soffice)→ pdf` | |
| `doc → md` | `doc →(soffice)→ docx →(pandoc)→ md` | |
| `pdf → md` | `pdf →(firecrawl)→ md` | Direct path; floor does not apply |
| `pdf → docx` | Rejected | Only path passes through content extraction; layout would be lost. Allowed with a warning when `allow_quality_loss=true` (the default) |
| `png → xlsx` | Rejected | No combination of engines reaches the target |

## Authentication

Morphyard is an OAuth 2.1 resource server. It issues no tokens and stores no users. `src/auth/` configures FastMCP's `JWTVerifier` with `jwks_uri = <MCP_GATE_URL>/.well-known/jwks.json`, the expected issuer and audience, and optional `required_scopes`; RS256 bearer tokens issued by [MCP Gate](https://github.com/xianhong1208/MCP_Gate) are verified offline against that JWKS. The server publishes `/.well-known/oauth-protected-resource/mcp` so OAuth-aware MCP clients can discover the authorisation server.

Offline verification alone cannot see revocations, so `auth.revocation` (off by default) adds MCP Gate's revocation feed: `src/auth/revocation.py` runs a poller for the app's lifetime (started and stopped in `create_app`'s lifespan) that mirrors `POST <issuer>/oauth/revoked` into an in-memory `jti -> exp` map — a full fetch first and hourly, incremental `since` polls in between, jitter and exponential backoff on errors — and `src/auth/fastmcp_verifier.py` (a `JWTVerifier` subclass) rejects listed `jti`s with the usual 401 `invalid_token`. `fail_mode: open` keeps accepting tokens while the feed is unreachable; `closed` rejects all of them once the list is stale. The feed needs a confidential client bound to Morphyard in MCP Gate ([configuration.md → *Token revocation*](configuration.md#token-revocation)); its state is reported by `GET /health`.

Without authentication (or with `web.sign_in: off` or `auth.mcp_key`, for `/api/web` only) there is no token to check, so `src/middleware/host_guard.py` checks the `Host` header instead. It refuses names that someone else could own, which stops a website from reaching the server through a visitor's browser by DNS rebinding. Ordinary cross-site calls already fail because the server grants no CORS preflight.

## Testing

Three layers with deliberately separate responsibilities:

```bash
uv run pytest                              # logic, < 1 s
uv run python scripts/sweep_routes.py      # engines, ~70 s

# Protocol check: start the server in another terminal first, with authentication off
AUTH_ENABLED=false SERVER_PORT=5056 MORPHYARD_BASE_URL=http://127.0.0.1:5056 MORPHYARD_REVOCATION_ENABLED=false uv run python main.py
uv run python scripts/mcp_smoke.py
```

| Layer | Question it answers | Notes |
|---|---|---|
| `pytest` | Is the logic right? | Engine availability is pinned with `patch.dict`. Otherwise the same suite passes on a developer machine with Pandoc installed and fails on a clean CI runner for reasons unrelated to the code under test. |
| `scripts/sweep_routes.py` | Do the engines actually produce valid output? | Executes every route the capability matrix advertises and validates output by magic bytes and content checks. Run after upgrading `firecrawl-anydoc`, Pandoc or LibreOffice, after changing the route table, and after deploying to a new environment. |
| `scripts/mcp_smoke.py` | Can a client really use the tools? | Drives six user scenarios (read a document, convert to PDF, extract pages, a rejected request, an explicit quality downgrade, a capability query) through a real MCP client. |

Each layer has caught a class of bug the others cannot:

- The route sweep found on its first run that six `→ rtf` routes produced RTF fragments without the `{\rtf1\ansi` header, which Word cannot open. Byte counts were plausible, no exception was raised, and every layer reported success; only structural validation of the output revealed it.
- The protocol smoke test found that every list-returning tool lacked `output_schema=None`, so clients received `Output validation error`. The tool functions returned normally, so unit tests structurally could not detect it.

### Validation status

Measured with Pandoc, LibreOffice (writer / calc / impress), Tesseract (chi_tra / eng) and Poppler all installed:

| Item | Result |
|---|---|
| Unit tests | All passing |
| Full route sweep | 162 / 162 |
| firecrawl input formats | 13 / 13 (pdf, docx, doc, odt, rtf, epub, xlsx, xls, ods, pptx, ppt, odp, csv) |
| OCR routes (image → text) | 12 / 12; Chinese and English correct |
| Scanned-PDF automatic fallback | Pass |

Known quality gaps (conversion succeeds; result is imperfect):

- **Tables in `.ppt` (1997–2003 binary) are flattened to plain text**, not Markdown tables. The other twelve firecrawl input formats preserve table structure; `.pptx` is unaffected.
- **Table recovery from PDF is heuristic** and depends on how the source drew the table. A PDF produced from DOCX usually recovers as a table; a complex layout may not.

## Known limits

### 50 MB per file

`convert.max_input_mb` in `config/config.yaml` (default 50) drives two limits from one setting:

```
convert.max_input_mb = 50
    ├── service-level check      50 MB    → over the limit: "file too large" plus guidance
    └── MCP transport body limit 75 MiB   → ×1.5, covering base64's 4/3 expansion and JSON overhead
```

The transport limit must exceed the service limit. Otherwise a large upload is rejected by the MCP SDK with a bare HTTP 413 before the service sees it; the model cannot interpret that response and retries (five consecutive retries were observed in logs). The SDK default is 4 MiB, which in practice accepts files of only about 3 MB. FastMCP does not expose this parameter, so `_raise_mcp_body_limit()` in `app.py` patches the default on the MCP SDK base class. The function can be removed once FastMCP exposes an official setting.

### 30 OCR pages

`MAX_OCR_PAGES` in `engines/ocr.py`. Longer scanned PDFs are truncated and the output says so; use `pdf_extract_pages` first to select the range that matters.

### PDF → editable formats is lossy

This is a property of PDF, not of the service. Whether a table inside a PDF can be recovered as a Markdown table is heuristic and depends on how it was drawn; heading hierarchy is usually flattened to body text.

### Images are kept, but not their positions

Extracted images are appended at the end of the Markdown; for PDF sources the page number is noted. The two source families use different pipelines:

| Source | Pipeline | Position information |
|---|---|---|
| PDF | pypdf extracts XObjects, de-duplicated by content hash | Does not exist: PDF has drawing coordinates, not reading order |
| docx / pptx / odt / epub | Assets from firecrawl's `to_document()` | Exists but unused (see below) |

Non-PDF sources do know where an image belongs: in firecrawl's document model an image is an inline element of `kind="image"` between the correct paragraphs, with `source.asset_id` pointing at `doc.assets[id]`. This is not used because `to_markdown()` drops images (keeping only alt text), and inserting them precisely would require reimplementing the whole Markdown serialiser (headings, tables, lists, footnotes, styles). Rewriting something that already works well for one feature is not worthwhile. If it is done later, the entry point is `Document.blocks`, not `to_markdown()`.

Images under 2 KB (`MIN_IMAGE_BYTES`) are treated as decorative (rules, icons, textures) and skipped; extraction stops at 40 images (`MAX_IMAGES`) or 15 MB in total (`MAX_TOTAL_IMAGE_BYTES`).

### One injected file per call

Hosts that inject uploaded files skip non-string parameters, so a list of files can never be filled by injection (see [artifact injection](#hosts-that-inject-uploaded-files-artifact-injection)). `pdf_merge` (1.3) therefore takes its files as base64 items or `file_id`s the model passes itself; several injected uploads in one call are planned for 1.4 (#36).

### firecrawl-anydoc maturity

`firecrawl-anydoc` is new (first released 2026-08; this project pins 0.1.8) and its API may still change. After upgrading, run `scripts/sweep_routes.py`, not only `pytest`. It performs one-way document → Markdown extraction only; file generation still relies on LibreOffice and Pandoc.

### `.xlsb` is not supported

firecrawl's extension table maps `.xlsb` to its xlsx handler, but XLSB stores BIFF12 binary (`xl/workbook.bin`) rather than XML, and a synthesised BIFF12 container is rejected with `MalformedError`. `_EXT_ALIASES` therefore deliberately excludes it. LibreOffice cannot export XLSB, so the behaviour could not be confirmed with a real file; before adding support, verify with an `.xlsb` produced by Excel rather than trusting the extension mapping. By contrast `.docm`, `.xlsm`, `.pptm` and `.ppsx` have been verified and are in the alias table.
