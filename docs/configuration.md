# Configuration

[繁體中文](configuration.zh-TW.md) · [README](../README.md)

Everything is in [`config/config.yaml`](../config/config.yaml) and reads environment variables with `${VAR:-default}`. [`.env.example`](../.env.example) lists them:

| Variable | Default | Description |
|---|---|---|
| `SERVER_HOST` / `SERVER_PORT` | `0.0.0.0` / `5055` | Bind address. |
| `MCP_GATE_URL` | `http://localhost:4568` | The MCP Gate that issues tokens (`auth.issuer`). Not used with `AUTH_ENABLED=false`. |
| `MORPHYARD_BASE_URL` | `http://127.0.0.1:5055` | The address this server is reached at. The token audience is `<MORPHYARD_BASE_URL>/mcp` and must equal the service registered in MCP Gate; it also appears in the protected-resource metadata. |
| `AUTH_ENABLED` | `true` | `true`: people and clients sign in with MCP Gate. `false`: Morphyard runs on its own, without sign-in. See [Who can use it](#who-can-use-it). |
| `MORPHYARD_MCP_KEY` | empty | With `AUTH_ENABLED=false`: a key that `/mcp` then asks for. At least 16 letters, digits and `- . _ ~ + /`. See [A key for /mcp](#a-key-for-mcp). |
| `MAX_INPUT_MB` | `50` | Per-file limit; also raises the MCP transport body limit (×1.5). |
| `ENGINE_TIMEOUT` | engine default | Seconds per engine call, applied to every engine. Unset keeps each engine's own limit: LibreOffice 180, Pandoc 120, OCR 300, searchable PDF (`pdf_ocr`) 900. |
| `MORPHYARD_MAX_CONCURRENT_CONVERSIONS` | CPUs, at most 8 | Conversions running at once, all engines together. See [Concurrent conversions](#concurrent-conversions). |
| `MORPHYARD_MAX_QUEUED_CONVERSIONS` | 4 × the limit | How many more wait for a slot; `0` refuses at once when every slot is taken. |
| `MORPHYARD_QUEUE_TIMEOUT` | `30` | Seconds a request may wait for a slot before it is refused as busy. MCP tool calls run as jobs and are not bound by it (see [Jobs](#jobs)). |
| `MORPHYARD_DATA_DIR` | `./data` | Stored files and the generated link-signing key. See [Stored files and download links](#stored-files-and-download-links). |
| `MORPHYARD_PUBLIC_URL` | `MORPHYARD_BASE_URL` | Address download links point at. |
| `MORPHYARD_SIGNING_KEY` | generated | Key that signs download links. |
| `MORPHYARD_FILE_TTL_SEC` | `3600` | Seconds a stored file is kept (at most 86400). |
| `MORPHYARD_STORE_MAX_MB` / `MORPHYARD_STORE_OWNER_MAX_MB` | `2048` / `512` | Store caps: whole store, per person. |
| `MORPHYARD_RESULT_DELIVERY` / `MORPHYARD_INLINE_MAX_MB` | `auto` / `10` | How tools return files. See [Delivery modes](#delivery-modes). |
| `MORPHYARD_JOB_WAIT_SEC` | `20` | Seconds a call waits for its conversion before answering with a job id; also the longest `job_status` wait (at most 120). See [Jobs](#jobs). |
| `MORPHYARD_MAX_JOBS_PER_OWNER` / `MORPHYARD_MAX_JOBS` | `5` / `64` | Jobs queued or running at once: per person, and on the server. |
| `MORPHYARD_JOB_MAX_SEC` | `1800` | A job is stopped after this many seconds, its wait in the queue included. |
| `MORPHYARD_URL_FETCH` | `true` | Tools take a file by `url`. `false` refuses every URL. See [URL inputs](#url-inputs). |
| `MORPHYARD_URL_ALLOW` / `MORPHYARD_URL_DENY` | empty | Comma lists of networks (CIDR) and exact host names: LAN hosts that may be fetched, and hosts that never are (deny wins). |
| `MORPHYARD_URL_TIMEOUT_SEC` | `60` | Seconds for a whole fetch, redirects included (at most 600). |
| `MORPHYARD_TOOL_POLICY_ENABLED` | `false` | MCP Gate tool approvals, access rules, quotas and call reports. See [Tool approvals, access rules and quotas](#tool-approvals-access-rules-and-quotas). |
| `MORPHYARD_WEB_ENABLED` | `true` | The web app: its pages and their API, `/api/web`. See [Web app](#web-app). |
| `MORPHYARD_WEB_SIGN_IN` | `auto` | `auto`: people sign in to the web app with MCP Gate when `AUTH_ENABLED=true`. `off`: nobody signs in to it. |
| `LOG_LEVEL` | `INFO` | Level of the console output. The files in `logs/` always include DEBUG; `logging.max_size` (10 MB) and `logging.backup_count` (3) in `config/config.yaml` limit them, and older files are deleted. Neither holds file contents, passwords, document text or signed links: tool arguments are logged as names, formats, numbers and lengths. |

In the YAML, `auth.required_scopes` lets you demand a scope such as `mcp:tools:invoke` on every token, and `auth.audience` overrides the derived audience for the rare case where the registered resource URI is not `<base_url>/mcp`.

## Who can use it

| Settings | Web app | `/mcp` | Needs MCP Gate |
|---|---|---|---|
| `AUTH_ENABLED=false` | anyone who can reach the server | anyone who can reach the server | no |
| `AUTH_ENABLED=false` and `MORPHYARD_MCP_KEY` set | anyone who can reach the server | with the key | no |
| `AUTH_ENABLED=true` and `MORPHYARD_WEB_SIGN_IN=off` | anyone who can reach the server | with a token | yes |
| `AUTH_ENABLED=true` (the default) | after signing in | with a token | yes |

**Without sign-in, the network is the only protection.** Bind the port to your own computer (`-p 127.0.0.1:5055:5055` in Docker, `SERVER_HOST=127.0.0.1` without it), or open it only on a network you trust.

- **Files:** in the web app each browser sees only its own files and jobs. Over `/mcp` without a token everybody is the same person: they share jobs, stored files and the limits per person.
- **Names:** where nobody signs in, Morphyard answers only at an IP address, at a local name (`localhost`, a name without a dot, or one ending in `.local`, `.internal` or `.home.arpa`) and at the names in `MORPHYARD_BASE_URL` and `MORPHYARD_PUBLIC_URL`. Any other name gets `421 host_not_allowed`. This keeps a website from pointing its own name at your server and using it through your browser. `/health` answers at any name. If you open Morphyard at a name such as `morphyard.example.com`, set `MORPHYARD_BASE_URL` to it.

### A key for /mcp

Without MCP Gate, `MORPHYARD_MCP_KEY` protects `/mcp` with one key. Make it with `openssl rand -hex 32`. Clients send it as `Authorization: Bearer <key>`; without it `/mcp` answers `401`.

- **It protects `/mcp` only.** Whoever can reach the server can still convert files in the web app. `MORPHYARD_WEB_ENABLED=false` turns the web app off.
- **Everybody with the key is the same person:** they share jobs, stored files and the limits per person. For several people, or to decide who may use which tool, use MCP Gate.
- **The key travels as plain text over `http`.** On a network you do not trust, put Morphyard behind a proxy with `https`.
- **To change it,** set a new value and restart. The old key stops working; stored files stay.
- With the key set, `/mcp` answers at any host name. The rule about names above still holds for the web app.
- Morphyard does not start if the key is set while `AUTH_ENABLED` is `true`, if it is too short, or if it is written into `config/config.yaml` instead of the environment.

## Concurrent conversions

Each conversion takes one slot for its whole run (every hop of a multi-hop path included), whichever engine does the work: LibreOffice, Pandoc, Tesseract, Poppler or the built-in ones. There is one limit for all engines, not one each, because they all compete for the same CPU and memory and a request uses its engines one after another; a slot is at most one engine process at a time. `list_supported_conversions` and `inspect_document` take no slot.

A request that finds every slot taken waits in a first-in, first-out queue. It is refused straight away when `MORPHYARD_MAX_QUEUED_CONVERSIONS` requests are already waiting. MCP tool calls run as [jobs](#jobs) and wait in the queue as long as they need (up to `MORPHYARD_JOB_MAX_SEC`); `MORPHYARD_QUEUE_TIMEOUT` applies only to other callers of the conversion service. The refusal is an MCP tool error that says the server is busy, that nothing was started and to retry the same call after a few seconds (over HTTP it would be `503` with a `Retry-After` header). `GET /health` shows the current state under `conversions`: `running`, `queued` and the three limits.

The default limit is the number of CPUs the process may use, capped at 8 because LibreOffice and Tesseract need a few hundred MB each and memory usually runs out before CPUs do. Raise it on a large machine with memory to spare; lower it on a small one. Each waiting request holds its upload in memory (up to `MAX_INPUT_MB`), which is what the queue length bounds. The limit applies per server process: with several workers or replicas, each has its own.

## Jobs

Every tool that converts (all but `list_supported_conversions`, `inspect_document` and `pdf_metadata`) runs its work as a **job**. The call waits up to `MORPHYARD_JOB_WAIT_SEC` (20 s) for it:

- **Done in time:** the reply is exactly the one the tool always gave, and no job is kept. Most conversions take a few seconds, so most hosts never see a job.
- **Still running:** the reply is one text block with the job id and how to poll, for example
  `Still working on convert_document (job_id j_…): running for 20.1 s. Call job_status with job_id "j_…" to get the result; …`.
  The conversion keeps going on the server.

Three tools reach a job:

| Tool | What it does |
|---|---|
| `job_status(job_id, wait_sec=20)` | Waits until the job is done (at most `MORPHYARD_JOB_WAIT_SEC`) and returns what the original tool would have returned: the file(s) with their links under the [delivery mode](#delivery-modes), the text, or the same error. Still running → the same handle again. It can be called again after the job is done. |
| `job_cancel(job_id)` | Stops a queued or running job: its engine processes (LibreOffice and the processes it starts, Pandoc, Tesseract, Poppler) are killed, its conversion slot goes to the next job in the queue, and nothing is kept. |
| `job_list()` | Your jobs, newest first: id, tool, status (`queued`, `running`, `completed`, `failed`, `cancelled`), seconds, queue position, last progress message. |

Why 20 s: clients give up on long calls (Claude Code moves a call to the background after about 120 s and then drops its progress; Cursor's remote calls fail after about 300 s), and a call that answers in 20 s stays under all of them. Progress is sent as MCP `notifications/progress` when the request carries a `_meta.progressToken` (queue position, start, the engine's steps), both on the original call and on `job_status`, but nothing depends on it: few clients show it.

Rules:

- **A job belongs to the person who started it** (the token's `sub`; without authentication everyone is the same person). Another person's job id gets the same "unknown job" answer as an id that never existed, from all three tools.
- **Caps:** `MORPHYARD_MAX_JOBS_PER_OWNER` (5) jobs queued or running per person, `MORPHYARD_MAX_JOBS` (64) on the server; over either, the call is refused at once and nothing starts. With authentication off everyone shares the per-person cap. The conversion queue's own limit still applies: a job that would be number `MORPHYARD_MAX_QUEUED_CONVERSIONS` + 1 in line is refused as busy.
- **Time limit:** a job is stopped after `MORPHYARD_JOB_MAX_SEC` (30 min), queue wait included.
- **Kept for the file TTL:** a finished job is kept, with its result, as long as files are (`MORPHYARD_FILE_TTL_SEC`). A job that ends after its caller left keeps its result files in the [store](#stored-files-and-download-links) under every delivery mode, `inline` too (there is nowhere else to keep them); `job_status` then returns them as the mode says.
- **Jobs live in memory.** A restart loses every job: running ones stop (their engines die with the server) and `job_status` answers "unknown" for all ids. Files already kept stay until they expire, and their links keep working. Run the tool again after a restart.
- **A cancelled request:** if the MCP client cancels a call before it answered with a job id, the job is cancelled too (nobody holds its id). Once the id was handed out, only `job_cancel` stops it.

`GET /health` shows `jobs`: active, queued, kept and the limits.

## Stored files and download links

Morphyard keeps every result file on the server for a short time and hands out a signed download link to it, so a large result does not have to travel through the model's context as base64, and the next tool can take it by `file_id` instead of the bytes.

A link looks like `<MORPHYARD_PUBLIC_URL>/files/<file id>/<name>?exp=<unix time>&sig=<signature>`. **Anyone holding it can download the file until it expires**, the way S3 pre-signed URLs work: only the owner's tool call is given the link, which is where the owner check happens. A link works until its `exp` or until the file is deleted, whichever comes first. A wrong, expired or tampered link and a file that is gone all get the same `404`, so a link tells nobody whether a file ever existed. Downloads are served as attachments with `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`, `Referrer-Policy: no-referrer` and `Content-Security-Policy: sandbox`, so an HTML result never runs as a page on this server. The query string (the signature) is never written to the logs.

| Variable / setting | Default | Description |
|---|---|---|
| `MORPHYARD_DATA_DIR` (`files.data_dir`) | `./data` | The store lives in `<data_dir>/store`, the generated key in `<data_dir>/.signing_key`. The Docker image declares a volume at `/app/data`. |
| `MORPHYARD_PUBLIC_URL` (`files.public_url`) | `MORPHYARD_BASE_URL` | The address people's browsers and agents reach this server at. Set it when the MCP address is internal (behind a reverse proxy, or a LAN name). Startup warns when it is a loopback address while the server listens on all interfaces. |
| `MORPHYARD_SIGNING_KEY` (`files.signing_key`) | generated | At least 32 characters (`openssl rand -hex 32`). Unset: 32 random bytes are generated once into `<data_dir>/.signing_key` (mode 600). In the YAML it must stay an `${ENV_VAR}` reference; a literal value refuses to start. A key file that cannot be read, or is too short, also refuses to start — it is never replaced silently. |
| `MORPHYARD_FILE_TTL_SEC` (`files.ttl_sec`) | `3600` | How long a file is kept, at most 86400 (24 h). A tool may ask for less, never more. |
| `MORPHYARD_STORE_MAX_MB` (`files.max_total_mb`) | `2048` | The whole store. |
| `MORPHYARD_STORE_OWNER_MAX_MB` (`files.max_per_owner_mb`) | `512` | Per person (the token's `sub`; everyone is one person when authentication is off). |
| `files.sweep_interval_sec` | `60` | Expired files are deleted this often, and at startup. |
| `MORPHYARD_RESULT_DELIVERY` (`files.result_delivery`) | `auto` | How tools return files: `auto`, `inline`, `both` or `link`. See [Delivery modes](#delivery-modes). |
| `MORPHYARD_INLINE_MAX_MB` (`files.inline_max_mb`) | `10` | The `auto` threshold. |

**When the store is full** a new file is refused with a `storage_full` error that says when to retry; expired files are swept first, and a file that has not expired is never deleted to make room, so a link that was handed out keeps working until it says it expires. Each file sits in `<store>/<sha256 of the owner>/<file id>/` (no raw identity on disk) and is written under a temporary name, then renamed, so a crash never leaves half a file behind.

**Restarts** keep unexpired files and their links. Keep the key (`.signing_key` or `MORPHYARD_SIGNING_KEY`) together with the store: if the key is lost or changes while files are stored, their links can no longer be checked, so the files are deleted at startup with a warning. Losing the store with the key kept only loses the files. The index of stored files is held in memory, so one store belongs to one server process.

`GET /health` shows the store under `store`: `files`, `bytes`, `owners` and the caps — never file names or ids.

### Delivery modes

A tool that produces files puts each one in the store (owned by the caller: the token's `sub`, or `anonymous` when authentication is off) and replies with:

1. **Text:** the tool's summary, then one line per file with its name, size, `file_id` and download URL, and when the links expire. The URL is in the text because some clients (Claude Code among them) ignore `resource_link`.
2. **The file inline** as an MCP embedded resource (base64), exactly the block 1.3 sent — depending on the mode.
3. **A `resource_link`** per file: `uri` (the signed URL), `name`, `mimeType`, `size`, and a description with the expiry and `file_id`.

| Mode | Inline file | Link + `file_id` | Use it when |
|---|---|---|---|
| `auto` (default) | when the file is at most `MORPHYARD_INLINE_MAX_MB` (10 MB) | always | Hosts that turn an inline file into an artifact (a download in the chat) keep working for everyday results, and a large result no longer floods the model's context: it comes back as a link only, and the text says it is not attached. |
| `inline` | always | never (nothing is stored) | Exactly the 1.3 behaviour, for a host that cannot use links at all. Results are not stored, so they cannot be passed on by `file_id`; every result travels through the context, however large. |
| `both` | always | always | A host that needs the inline file and also wants links. Large results cost as much context as in 1.3. |
| `link` | never | always | Clients that read links (or a browser user): the smallest replies. A host that only understands inline files shows no download. |

`MORPHYARD_INLINE_MAX_MB` is per file: a `pdf_split` result can have its small parts inline and its large parts as links. A base64 file costs about 1.33 × its size in the reply, so the threshold is a trade-off between hosts that need the file inline and the model's context.

Answers without a file (`inspect_document`, `extract_text`, `pdf_metadata`, `list_supported_conversions`, or "this PDF is not encrypted") are unchanged in every mode.

If the store has no room for a result, the tool answers with an error that names the limit and when to retry, and nothing of that result is stored (a `pdf_split` is stored whole or not at all). A result larger than the per-person or total cap is refused as one that can never fit.

### "Server-sent event exceeded the 1048576 byte limit"

This error comes from the client. The Python MCP SDK (2.x), and FastMCP on top of it, refuse a single event larger than 1 MB, and a reply that carries files inline can be one large event. Slower conversions and pipelines answer that way, so an inline result over about 0.75 MB can fail while quick tools work. Claude Code accepts such replies (tested with a 5 MB event).

Fix it on either side:

- **In the client** (keeps inline files): raise or remove the limit.

  ```python
  from fastmcp import Client
  from fastmcp.client.transports import StreamableHttpTransport

  client = Client(StreamableHttpTransport("http://localhost:5055/mcp", max_sse_event_size=None))
  ```

  `None` removes the limit; a number is a size in bytes. With the MCP SDK alone, pass the same argument to `streamable_http_client`.
- **On the server** (for every client): `MORPHYARD_INLINE_MAX_MB=0.7` returns larger files as links only. The threshold is per file, so several small files in one reply can still exceed 1 MB together; `MORPHYARD_RESULT_DELIVERY=link` avoids that too. A host that only understands inline files then shows no download for the files sent as links.

### Chaining tools with file_id

Every tool that takes a file also takes `file_id` in place of `file_content` (and `pdf_merge` items take `{file_id}` in place of `{file_content, file_name}`). The file is read from the store, so a multi-step job never sends a result back through the model:

```python
r1 = await client.call_tool("convert_document", {"file_content": md, "file_name": "report.md",
                                                 "target_format": "pdf", "output_name": "report"})
# r1's text: "- report.pdf (20.8 KB, file_id f_o2UZ…): http://…/files/f_o2UZ…/report.pdf?exp=…&sig=…"
r2 = await client.call_tool("pdf_watermark", {"text": "DRAFT", "file_id": "f_o2UZ…"})
r3 = await client.call_tool("pdf_compress", {"file_id": "<file_id from r2>"})
```

- Give one of `file_content`, `file_id` and `url`, never two. An empty `file_id` counts as not given (a host that injects an upload blanks the parameter the reference was in).
- A `file_id` works only for the person whose call produced it, until it expires. An id that is unknown, expired or someone else's gets the same answer, so it never tells whether a file exists. With authentication off, everyone is the same person (`anonymous`).
- `file_name` / `mime_type` may still be given with a `file_id`; otherwise the stored name and type are used. The usual 50 MB input limit applies.

## Docker user

Since 1.5.1 the server in the Docker image runs as the user `morphyard` (uid and gid 10001). The container still starts as root, only to give the data folder (`MORPHYARD_DATA_DIR`, `/app/data` by default) and `/app/logs` to that user.

- **Existing volumes** need nothing: files written by the root server of 1.5.0 change owner at the first start. Going back to 1.5.0 works too.
- **A bind mount** (`-v ./data:/app/data`) changes owner on the host as well. Use a folder that holds nothing else.
- **Files you mount**, such as your own `config.yaml`, must be readable by uid 10001. A file with mode 600 that belongs to root is not.
- **Without root at all**: `docker run --user 10001:10001`, also with `--cap-drop ALL`; in Kubernetes `runAsNonRoot: true`, `runAsUser: 10001`, `fsGroup: 10001`. The owner of existing files is then not changed, so start once without `--user` on a volume from 1.5.0.
- **`--cap-drop ALL` without `--user`** does not start: changing the owner and the user needs those capabilities.

## URL inputs

Every tool that takes a file also takes `url`: an http or https address Morphyard downloads the file from (and `pdf_merge` items take `{url}`). The name comes from the server's `Content-Disposition`, else the last part of the URL path, unless `file_name` is given; the format is detected as for any input. The usual input limit (`MAX_INPUT_MB`) applies.

```python
await client.call_tool("convert_document", {"url": "https://example.org/report.docx",
                                            "target_format": "pdf", "output_name": "report"})
```

A server that fetches what a caller names can be pointed at places only the server can reach (server-side request forgery). Morphyard therefore fetches **public addresses only**, by default:

- **http and https only.** `file:`, `ftp:`, `gopher:`, `data:` and the rest are refused, and so is a URL with a user name or password in it (`user:pass@host`): no credentials, cookies or proxies are ever used.
- **Every address must be public.** The host is resolved, and if any address it resolves to is loopback, private (10/8, 172.16/12, 192.168/16, fc00::/7), link-local (169.254/16, where cloud metadata lives; fe80::/10), carrier-grade NAT (100.64/10), benchmark, reserved, multicast or `0.0.0.0`, the URL is refused. IPv6 addresses that carry an IPv4 address (`::ffff:127.0.0.1`, 6to4, NAT64) are judged by that IPv4 address. Odd spellings such as `2130706433`, `0177.0.0.1` or `0x7f.1` are resolved to the address they mean and refused like it.
- **The connection goes to the address that was checked.** The name is resolved once per connection and never again, so a DNS answer that changes between the check and the connection (DNS rebinding) cannot reach another address. TLS still checks the certificate against the host name.
- **Redirects** are followed by hand, at most 5, and each hop is checked like the first URL; a redirect from https to http is refused.
- **Size and time.** A `Content-Length` over the limit is refused before reading; the body is counted while it arrives, after gzip or deflate decoding, so a compressed "bomb" stops at the limit (other content codings are refused). 10 s to connect, 15 s without data, and `MORPHYARD_URL_TIMEOUT_SEC` (60 s) for the whole fetch.
- **Own links.** A download link of this server (`<MORPHYARD_PUBLIC_URL>/files/…`) is read from the store after its signature is checked, never fetched; an expired or altered link is refused. Like the link itself, it works for anyone holding it.
- **Logs** show the scheme, host and port of a URL, never its path or query string (presigned URLs carry secrets there).

For a server on a LAN, `MORPHYARD_URL_ALLOW` opens chosen hosts: `MORPHYARD_URL_ALLOW=192.168.1.0/24,nas.lan` lets URLs reach that network and the host named `nas.lan` (exact name, any address it resolves to). Only the public-address rule is lifted: scheme, credentials, redirects, size and time limits still apply, and `0.0.0.0` and multicast are never fetched. `MORPHYARD_URL_DENY` takes the same forms and refuses them always, public addresses included; deny wins over allow. Allowing `127.0.0.0/8` lets URLs reach services on Morphyard's own machine, so think before doing it. A proxy would defeat the address check, so none is used, whatever `HTTP_PROXY` says.

## Several files per call and uploads

`pdf_merge` (2–20 PDFs) and `images_to_pdf` (1–20 images, one page each) take `files`, a list in which every item is one file:

- `{"file_id": "f_…"}`: a file kept on the server (a result, a file stored with `store_file`, or an upload made with `create_upload`), or
- `{"file_content": "<base64>", "file_name": "a.pdf"}`: the file itself, or
- `{"url": "https://…"}`: a file Morphyard downloads (see [URL inputs](#url-inputs)).

Exactly one of the three per item. A wrong item is refused before anything is read, and every error names the item (`File #2 in files (b.pdf): …`). The files of one call may add up to 200 MB; each one is still held to the 50 MB input limit. `images_to_pdf` still takes a single image or a ZIP of images in `file_content` / `file_id` instead.

There are two ways to get several files onto the server without the model copying base64:

**`store_file`, for hosts that inject one upload per call.** Many hosts put an uploaded file into a tool's `file_content` parameter, one per call, so a model cannot pass three uploads to `pdf_merge` in one call. `store_file` takes one file through the same `file_content` / `file_name` / `mime_type` parameters and keeps it unchanged, answering with its `file_id`. The model calls it once per upload, then makes one call with all the `file_id`s:

```text
store_file(file_content="[Uploaded Artifact: \"a.pdf\"]")  -> file_id f_A…
store_file(file_content="[Uploaded Artifact: \"b.pdf\"]")  -> file_id f_B…
pdf_merge(files=[{"file_id": "f_A…"}, {"file_id": "f_B…"}])
```

**`create_upload`, for clients that can send HTTP.** `create_upload(file_name, size_bytes?)` answers with a `file_id` and a signed upload URL:

```bash
curl -T scan.pdf 'https://morphyard.example/uploads/f_…?exp=…&max=…&sig=…'
# 201 {"file_id": "f_…", "name": "scan.pdf", "size": 48213, "sha256": "…", "expires_at": …}
```

- The URL takes one `PUT` of the raw bytes (plain or chunked) within 15 minutes, then the `file_id` works as input. It can be used once: a second `PUT` after a stored upload gets 409. A refused or broken-off upload stores nothing, and the URL can be tried again until it expires.
- The URL is the only credential, like a download link: whoever holds it can send the file. The file always belongs to the person whose call made the URL; nobody else can use its `file_id`.
- At most `size_bytes` (when given) or the 50 MB input limit. The limit is checked against `Content-Length` and again while the body is read, so a wrong `Content-Length` or a chunked body cannot get past it (413).
- The upload counts toward its owner's share of the store: when the URL's limit does not fit, the `PUT` gets 507 `storage_full` (with `Retry-After` when waiting for older files to expire would help) before the body is read.
- A tampered, expired or unknown URL gets one and the same 404. Query strings (the signature) never reach the logs.
- Pending uploads live in memory: a restart forgets them, and their URLs then get 404. Bodies are received into `<MORPHYARD_DATA_DIR>/uploads/`, deleted when the request ends and emptied at startup.

Files stored either way are kept like results (`MORPHYARD_FILE_TTL_SEC`) and count toward the same caps.

## Token revocation

Morphyard verifies MCP Gate tokens offline, so by default a token revoked in MCP Gate keeps working here until it expires — and a personal access token can live up to a year. Turn on the **revocation feed** and Morphyard polls MCP Gate's `POST /oauth/revoked` in the background (every `poll_interval_sec`, with jitter and error backoff), keeps the revoked-but-unexpired `jti`s in memory, and answers a listed token on `/mcp` with 401 `invalid_token`. A revocation takes effect within about one poll interval.

| Variable / setting | Default | Description |
|---|---|---|
| `MORPHYARD_REVOCATION_ENABLED` (`auth.revocation.enabled`) | `false` | Turn the feed on. Off = nothing is polled. |
| `MORPHYARD_REVOCATION_CLIENT_ID` | — | The resource-server client registered in MCP Gate (below). |
| `MORPHYARD_REVOCATION_CLIENT_SECRET` | — | Its secret. In the YAML it **must** stay an `${ENV_VAR}` reference; a literal value refuses to start. |
| `MORPHYARD_REVOCATION_POLL_INTERVAL` (`poll_interval_sec`) | `30` | Seconds between polls (5–3600). |
| `MORPHYARD_REVOCATION_FAIL_MODE` (`fail_mode`) | `open` | When MCP Gate is unreachable: `open` keeps accepting tokens and logs loudly; `closed` rejects every token once no poll has succeeded for `stale_after_intervals` × `poll_interval_sec` (YAML, default 4), and until the first poll after startup succeeds. |

The first poll fetches the whole list; later polls ask only for revocations since the previous one (with a 30 s overlap), and a full fetch repeats every hour. Entries are dropped once the token would have expired anyway. Startup logs whether the feed is enabled, and `GET /health` reports it under `revocation` (`last_success`, `revoked_count`, `consecutive_failures`, `last_error`, `stale`); a stale feed turns `status` into `degraded`.

**Setting it up** (once per deployment):

1. **Register a confidential client in MCP Gate.** Console → *OAuth Clients* → *Register trusted client*. Name it e.g. `Morphyard revocation feed`; leave *Redirect URIs* empty; under *Grant types* select only `client_credentials`; *Token endpoint authentication*: **Client secret (POST body)** (HTTP Basic works too — MCP Gate accepts either); *Resource server for*: **Morphyard**. Register, then copy the `client_id` (`mcpc_…`) and the client secret — the secret is shown once.
2. **Bind it to Morphyard** — already done if you picked *Resource server for* in step 1. Otherwise, on the client's row click the server icon (*Resource server…*), choose the Morphyard service and *Save*; or call `PUT /api/oauth/clients/<client_id>/resource-server` with `{"service_id": "<Morphyard service id>"}` as a console admin. The row then reads *Resource server for Morphyard*. The feed lists only tokens whose audience is that service's audience, so it must equal `<MORPHYARD_BASE_URL>/mcp`.
3. **Give Morphyard the credentials** in its environment (or `.env`), then restart:
   ```bash
   MORPHYARD_REVOCATION_ENABLED=true
   MORPHYARD_REVOCATION_CLIENT_ID=mcpc_...
   MORPHYARD_REVOCATION_CLIENT_SECRET=...
   ```
4. **Check it.** The startup log says `MCP Gate revocation feed: ENABLED …`; `curl -s localhost:5055/health` shows a recent `revocation.last_success`. Revoke a test token in MCP Gate; within `poll_interval_sec` a call to `/mcp` with it gets 401. `HTTP 401: invalid_client` in `last_error` means wrong credentials; `HTTP 403: unauthorized_client` means the client is not bound to a server.

## Tool approvals, access rules and quotas

Off by default. Turn it on and Morphyard runs MCP Gate's own server-side middleware on its tools (approvals and rules need MCP Gate 1.6, quotas and call reports 1.7; `src/auth/mcp_gate_hooks.py` is an unmodified copy of MCP Gate's `examples/mcp_gate_hooks.py`):

- **Approvals.** Only tool definitions an admin approved in MCP Gate's console are listed by `tools/list` and run by `tools/call`. Each definition is pinned by a SHA-256 hash, so a changed description counts as a new definition. A definition MCP Gate does not know yet is hidden at once and reported to it, and waits in the console as pending. A refused call gets the same answer as an unknown tool: `Tool '<name>' is not available on this server.`
- **Access rules.** The rules set on Morphyard's *Access* tab in MCP Gate apply to each token (its `jti`, `client_id`, `sub` and `scope`). A tool denied to the caller, or outside its "only these tools" rule, is hidden and refused like an unknown tool. A tool in a scope the token lacks is listed, and its call gets **HTTP 403** `WWW-Authenticate: Bearer error="insufficient_scope", scope="<scope>"`. A client that supports step-up asks the user for that scope and retries. Other clients show the reason, which names the scope. A change in the console reaches Morphyard within one poll.
- **Quotas.** The limits per minute and per day set on the *Access* tab. A call over a limit is refused with an error that says when to try again: `Quota reached for tool 'pdf_rotate': 100 calls per day. Try again in 5 h 12 min.`
- **Call reports.** Every tool call is reported to MCP Gate's *Tool Calls* page in the background: tool name, token id, outcome, a reason code, start time and duration. Arguments, file names, results and error messages are not sent. MCP Gate counts the daily quotas from these reports.
- **Pipelines.** Each `pipeline` step is checked, counted and reported as if its tool were called directly, so neither a rule nor a quota can be bypassed through `pipeline`. A refused step answers `Step k of n (<tool>): …` as a tool error, not as a 403. When one step has no room left in a quota, nothing runs and no step is counted.

What the counts do and do not cover:

- The `pipeline` call itself also counts, so a pipeline of two steps uses three calls of a quota on every tool.
- A step counts once, however many files it runs on. A direct call of a one-file tool counts once per file.
- A step that did not run because an earlier one failed is not reported, and its daily count is given back at the next poll. Its per-minute count stays for the rest of that minute.
- A long conversion that answers with a `job_id` is reported as `ok` when the `job_id` is handed out; a later failure of the job is not reported. The steps of a pipeline are reported when they end.
- `job_status`, `job_list` and the other helper tools count like any other tool: a quota on every tool includes them.
- Per-minute limits are kept in memory and start at zero after a restart. Reports still waiting are sent at shutdown; if MCP Gate cannot be reached then, they are lost.

| Variable / setting | Default | Description |
|---|---|---|
| `MORPHYARD_TOOL_POLICY_ENABLED` (`auth.tool_policy.enabled`) | `false` | Turn it on. Off = nothing is polled, reported or cached, no quota applies, and every tool is listed to every valid token, as before. Needs authentication on; on with `AUTH_ENABLED=false` refuses to start. |
| `MORPHYARD_REVOCATION_CLIENT_ID` / `_SECRET` | — | The policy feed takes the same resource-server client as the revocation feed ([Token revocation](#token-revocation), steps 1–2), whether or not the revocation feed itself is on. Empty refuses to start; the secret must stay an `${ENV_VAR}` reference. |
| `MORPHYARD_TOOL_POLICY_POLL_INTERVAL` (`poll_interval_sec`) | `15` | Seconds between polls of `POST <MCP Gate>/oauth/policy` (5–3600). |
| `MORPHYARD_TOOL_POLICY_FAIL_MODE` (`fail_mode`) | `closed` | Before any policy was received (MCP Gate never reached, no cache): `closed` hides every tool, as MCP Gate recommends; `open` lists and runs every tool until the first policy arrives, and no rule applies until then. |

The last policy received is cached in `<MORPHYARD_DATA_DIR>/mcp_gate_policy.json` (mode 600, written atomically). While MCP Gate is unreachable that policy keeps applying, also across a restart. Protect the file like the data directory: whoever can write it can loosen the policy until the next successful poll. Morphyard still verifies tokens against MCP Gate's JWKS, which it fetches on first use, so after a restart with MCP Gate down no token verifies until MCP Gate answers.

Startup logs `MCP Gate tool approvals, access rules, quotas and call reports: ENABLED …` or `off`. `GET /health` reports `tool_policy`: `state` is `feed` (from MCP Gate), `cache` (from the cache file, MCP Gate not answered yet), `open`, or `closed` (every tool hidden, which turns `status` into `degraded`). It also reports how many approved definitions, rules, scoped tools and quotas the policy holds.

**Setting it up:**

1. Set up the resource-server client as for the [revocation feed](#token-revocation) (steps 1–2), and set `MORPHYARD_REVOCATION_CLIENT_ID` / `_SECRET`.
2. Set `MORPHYARD_TOOL_POLICY_ENABLED=true` and restart. On the first call Morphyard reports its tools; a new service's tools wait as pending in MCP Gate (*Services → Morphyard → Tools*) and stay hidden until approved. *Approve all* approves a service's first list in one step.
3. **Check it.** In MCP Gate, Morphyard's page shows *Tool approvals: enforced* and **Access rules enforced**, and a call you make appears under *Tool Calls* within about 10 seconds. `curl -s localhost:5055/health` shows `tool_policy.state: feed`.

To update the copy of the hooks file, copy MCP Gate's `examples/mcp_gate_hooks.py` to `src/auth/mcp_gate_hooks.py`, copy its `tests/fixtures/tool_hash_vectors.json` and `tool_policy_vectors.json` to `tests/fixtures/mcp_gate/`, update `HOOKS_SOURCE` in `src/auth/tool_policy.py`, and run the tests: they check that the copy reproduces every golden vector.

## Web app

Open Morphyard's address in a browser: drop files, choose a tool, download the result or go on with it in the next tool. Each tool has its own address, such as `/tools/convert`. The pages are in English and Traditional Chinese; the first visit follows the browser's language. Every MCP tool that works on a file has a page (18 of them). You can go back to the result of any earlier step until the files are deleted or the page is reloaded.

The web app is on by default. `MORPHYARD_WEB_ENABLED=false` turns off the pages and their API, `/api/web`. The service page with the version and the notes for AI clients is at `/about`, and also at `/` while the web app is off.

- **With authentication on** people sign in with MCP Gate (below). A person has the same files and jobs here and over `/mcp`.
- **With authentication off** anyone who can reach the server can use it, as with `/mcp`. Each browser gets a random id in an HttpOnly cookie and sees only its own files and jobs.
- **With the tool policy on**, approvals, access rules, scopes and quotas apply to a run from the web app as to an MCP call of the same tool, and the run is reported to MCP Gate. Uploading and downloading a file is not a tool call: it is neither counted nor reported.
- The limits for file size, stored files and jobs are the ones above. The web app takes uploaded files only, not URLs.

### Signing in

There are two ways to sign in. The app offers the ones that work for the address it was opened at.

| Way | When it is offered |
|---|---|
| MCP Gate's sign-in page | The public address (`MORPHYARD_PUBLIC_URL`, or `MORPHYARD_BASE_URL` when that is empty) is `https`, or it is `localhost` and the app is opened on the same computer. MCP Gate sends people back to no other address. |
| A pasted token | Always. Use a personal access token issued in MCP Gate for this server. |

- **Nothing to set up in MCP Gate.** At the first sign-in Morphyard registers itself there as "Morphyard web app" and keeps the client in `<data folder>/web_client.json` (mode 600). With `OAUTH_DCR_AUTO_APPROVE=false` in MCP Gate, an admin approves that client once in its console.
- **Behind an https proxy**, set `MORPHYARD_PUBLIC_URL` to the address people open.
- **A session lasts up to 12 hours**, or until a pasted token expires. A restart of Morphyard signs everybody out. The browser gets a session id in an HttpOnly cookie, never a token.
- **Signing out** also revokes the sign-in in MCP Gate. A pasted token is not revoked.
- **Revoking a person's token in MCP Gate** ends the session when the [revocation feed](#token-revocation) is on. Without the feed it ends at the next renewal, when the access token expires (15 minutes by default in MCP Gate).

`MORPHYARD_WEB_SIGN_IN=off` opens the web app to anyone who can reach the server, while `/mcp` keeps asking for tokens. Use it only on a network you trust, and see [Who can use it](#who-can-use-it) for the names it answers at. Morphyard logs a warning at each start. MCP Gate's rules and quotas for a person do not apply to people who have not signed in, and their runs are not reported. Tools that are not approved, or that need a scope, stay closed to them.

The API can change in any release. Programs should use the MCP tools.

## Renamed variables

Morphyard was called AnyDoc before 1.2.2, and MCP Gate was called MCP Center. The old variable names are no longer read, so rename them in your environment or `.env` when you upgrade:

| Before 1.2.2 | Now |
|---|---|
| `MCP_CENTER_URL` | `MCP_GATE_URL` |
| `ANYDOC_BASE_URL` | `MORPHYARD_BASE_URL` |
| `ANYDOC_REVOCATION_ENABLED` | `MORPHYARD_REVOCATION_ENABLED` |
| `ANYDOC_REVOCATION_CLIENT_ID` | `MORPHYARD_REVOCATION_CLIENT_ID` |
| `ANYDOC_REVOCATION_CLIENT_SECRET` | `MORPHYARD_REVOCATION_CLIENT_SECRET` |
| `ANYDOC_REVOCATION_POLL_INTERVAL` | `MORPHYARD_REVOCATION_POLL_INTERVAL` |
| `ANYDOC_REVOCATION_FAIL_MODE` | `MORPHYARD_REVOCATION_FAIL_MODE` |
