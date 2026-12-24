# Roadmap

[繁體中文](ROADMAP.zh-TW.md)

Where Morphyard is going after 1.2. Today it is a document-conversion MCP server; over the next
versions it grows into a general file converter: a full PDF toolkit, multi-file jobs, a web app
with a page for every tool, then images, audio, video and more formats. Each line names what
users get, not how it is built. The order was agreed on 2026-11-13. Each version has a
[milestone](https://github.com/xianhong1208/morphyard/milestones) with one issue per item.

**Ground rules.** Morphyard stays MIT-licensed, so it uses no AGPL components: no PyMuPDF and no
Ghostscript. PDF compression uses qpdf/pikepdf, and OCR uses OCRmyPDF's path that needs no
Ghostscript. FFmpeg is an LGPL build, run as a separate program.

## Shipped

**1.0.0 (2026-09-10), the first release.** A document-conversion MCP server: Office ↔ PDF,
Markdown ↔ Word, spreadsheets, presentations, images, OCR of scanned pages, and PDF split,
extract, rotate and encrypt, as eight MCP tools. Sign-in through MCP Gate (OAuth 2.1).

**1.1.0 (2026-11-05), revocation.** A token revoked in MCP Gate stops working within one poll
interval (30 s by default) instead of at its expiry, through the opt-in revocation feed. MCP
Center was renamed MCP Gate, fastmcp 4, and every known dependency advisory fixed.

**1.1.1 (2026-11-09).** Morphyard reports its real version in `/openapi.json`, the landing page and
MCP serverInfo.

**1.2.0 (2026-11-09), safe Pandoc and CI.** Pandoc conversions can no longer read local files or
fetch URLs a document points at. Every pull request runs lint, unit tests, and every advertised
conversion against the real engines inside the Docker image.

**1.2.1 (2026-11-09), safe LibreOffice.** LibreOffice conversions can no longer read local files
or fetch URLs a document links to, and never run macros.

**1.2.2 (2026-11-13), new name, steady under load.** Renamed from AnyDoc to Morphyard; settings are read from `MORPHYARD_*` variables. LibreOffice profiles are deleted after every conversion, and stale ones are swept at startup. Conversions beyond a set number wait in a queue instead of all running at once.

**1.3.0 (2026-11-22), PDF toolkit.** Merge PDFs; add a text or image watermark; delete and reorder pages; compress; add page numbers, a header and a footer; unlock a PDF and set its permissions; read or strip metadata; turn PDF pages into images and images into a PDF. Nineteen MCP tools in all.

**1.4.0 (2026-11-27), bigger jobs.** Results come back as download links that expire after an hour, with a `file_id` any tool takes as input, so big files no longer flood the model's context (results up to 10 MB still come inline too). Conversions over 20 s run as jobs with progress and can be cancelled. Files can be given by URL, with a guard that refuses internal addresses. Several files in one call, including for hosts that inject one upload per call (`store_file`). A `pipeline` tool chains steps on the server, e.g. merge, then compress, then watermark. Twenty-five MCP tools in all.

**1.5.0 (2026-12-23), MCP Gate tool policy, clean logs, official image.** Opt-in: only tools approved in MCP Gate are listed and callable, and its access rules apply to each token. The log files no longer hold file contents, passwords, document text or signed links. The Docker image is published on Docker Hub for amd64 and arm64.

**1.5.1 (2026-12-24), Docker without root.** The server in the Docker image runs as a normal user. Old log files are deleted automatically. MCP Gate 1.7's quotas apply and tool calls are reported to it, when the tool policy is on.

**1.6.0 (2026-12-24), web app.** Every tool that works on a file has a page in the browser: drop files, choose options, download the result or go on with it in the next tool. In English and Traditional Chinese. People sign in through MCP Gate or with a token, which can be switched off on a trusted network, and Morphyard runs without MCP Gate from one Docker command.

See [CHANGELOG.md](CHANGELOG.md) for the details.

## Next

| Version | What you get |
|---|---|
| **1.7: what agents ask for most** | **Searchable PDFs** from scans (OCR text layer). **Tables in a PDF to XLSX or CSV.** **Fill in and flatten PDF forms.** **HEIC and AVIF** images, and image **resize, compress and EXIF removal**. **Sanitise** a document (scripts, embedded files, links). **Repair** a damaged PDF. |
| **1.8: audio and video** | **Convert and compress** audio and video, **trim** them, **extract the audio** from a video, make a **GIF** from a clip, and convert **subtitles** between SRT, VTT and ASS. |
| **1.9: more formats** | **HTML to PDF** with full page layout; **emails** (EML, MSG); **e-books** (through Calibre); **data formats**; **archives**; **SVG**. |

## Later

No version yet:

- **Redaction**: remove text and areas from a PDF for good.
- **Digital signatures** on PDFs.
- **PDF/A** for archiving.
- **CAD** drawings.
- **3D** models.
- **Fonts.**
- **Geodata.**
- **HWP** (Hangul word processor) documents.
