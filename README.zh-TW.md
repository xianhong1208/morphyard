# Morphyard

[![License: MIT](https://img.shields.io/github/license/xianhong1208/morphyard)](LICENSE)
[![CI](https://github.com/xianhong1208/morphyard/actions/workflows/ci.yml/badge.svg?branch=dev)](https://github.com/xianhong1208/morphyard/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/xianhong1208/morphyard)](https://github.com/xianhong1208/morphyard/releases/latest)

**架在自己伺服器上的文件轉換服務，人用瀏覽器操作，AI 助理透過 MCP 呼叫：交給它一個檔案，拿回你需要的格式 —— Office ↔ PDF、Markdown ↔ Word、試算表、簡報、圖片、OCR 與 PDF 頁面工具。**

前身為 AnyDoc；從舊版升級請見[改名的變數](docs/configuration.zh-TW.md#改名的變數)。

[English](README.md) · [工具與格式](docs/tools.zh-TW.md) · [設定](docs/configuration.zh-TW.md) · [架構](docs/architecture.md) · [發展路線圖](ROADMAP.zh-TW.md) · [Changelog](CHANGELOG.md)

Morphyard 可以獨立使用：[一個指令](#快速開始)就有網頁和 MCP 工具，任何支援 MCP 的 client（Claude Code、Claude Desktop、Cursor、FastMCP client）都能呼叫。有多人使用或需要控管權限時，再加上 [MCP Gate](#用-mcp-gate-登入)：這時 Morphyard 是一個 OAuth 2.1 resource server，透過 MCP Gate 的 JWKS 離線驗證其 RS256 token。它本身不儲存使用者，也不簽發 token。

## 一次呼叫長什麼樣子

Word 檔以 base64 傳入；回傳的 PDF 附有一段可以直接轉述給使用者的摘要、一個下載連結與一個 `file_id`（檔案在伺服器上保留一小時），檔案不超過 10 MB 時也會像以前一樣以 MCP embedded resource 附上檔案本身。以下取自對本機伺服器的實際執行（FastMCP client）：

```python
await client.call_tool("convert_document", {
    "file_content": "<base64 of report.docx>",
    "file_name": "report.docx",
    "target_format": "pdf",
    "output_name": "report",
})
```

```text
TEXT  Conversion complete: report.pdf
      Path: docx → pdf (engines: libreoffice)
      Size: 23.4 KB

      Download link (valid until 2026-11-24 09:56 UTC, about 60 min):
      - report.pdf (23.4 KB, file_id f_o2UZNq6ujcit_LQkGJ6Rcg): https://morphyard.example/files/f_o2UZNq6ujcit_LQkGJ6Rcg/report.pdf?exp=…&sig=…
      To use a result in another Morphyard tool, pass its file_id instead of file_content.
FILE  file:///report.pdf  application/pdf  23963 bytes
LINK  https://morphyard.example/files/f_o2UZNq6ujcit_LQkGJ6Rcg/report.pdf?exp=…&sig=…  report.pdf  23963 bytes
```

下一個工具可以用 `file_id` 處理這個結果，不必再傳檔案內容（例如對 `pdf_watermark` 傳 `{"text": "DRAFT", "file_id": "f_o2UZ…"}`）。超過 10 MB 的結果只回傳連結，不會塞滿模型的上下文；`MORPHYARD_RESULT_DELIVERY` 可切換 `auto`、`inline`（與 1.3 完全相同）、`both` 與 `link`，見[回傳方式](docs/configuration.zh-TW.md#回傳方式)。

對同一個檔案呼叫 `extract_text`，則會回傳給模型閱讀的 Markdown：

```markdown
# Quarterly report

| Region | Sales |
|--------|-------|
| North  | 120   |
| South  | 95    |

- North leads this quarter
```

## 最新消息

**1.6.0**（2026-12-24）：新增網頁應用程式。開啟伺服器的網址，拖入檔案，從 18 個工具中選一個，結果可以直接交給下一個工具，有英文與繁體中文。使用者透過 MCP Gate 或 token 登入；不接 MCP Gate 也能獨立使用，[一個 Docker 指令](#快速開始)就能開始。**更新前請注意：** 服務介紹頁從 `/` 搬到 `/about`。如果你關閉認證，又用網域名稱開啟 Morphyard，請把 `MORPHYARD_BASE_URL` 設成那個網址，其他名稱現在會被拒絕；這修補了一個漏洞，先前惡意網站可以透過你的瀏覽器連到這樣的伺服器。從 1.5.1 之前的版本更新時，也請先看 [Docker 使用者](docs/configuration.zh-TW.md#docker-使用者)。詳見 [CHANGELOG](CHANGELOG.md)，接下來的計畫見[發展路線圖](ROADMAP.zh-TW.md)。

## 主要特色

- **給人使用的網頁。** 用瀏覽器開啟伺服器的網址：拖入檔案、選工具，再下載結果，或直接交給下一個工具處理。有英文與繁體中文。搭配 MCP Gate 時，使用者要先登入，核准與配額和 MCP 呼叫相同。轉檔、文字辨識、合併、拆分、重排、浮水印、頁碼、加密等，每個檔案工具都有自己的頁面。見[網頁應用程式](docs/configuration.zh-TW.md#網頁應用程式)。
- **所有工具，一套契約。** `convert_document`、`extract_text`、`inspect_document`、`list_supported_conversions`、`pdf_extract_pages`、`pdf_split`、`pdf_rotate`、`pdf_protect`、`pdf_unlock`、`pdf_compress`、`pdf_metadata`、`pdf_strip_metadata`，以及頁面工具 `pdf_merge`、`pdf_delete_pages`、`pdf_reorder_pages`、`pdf_watermark`、`pdf_page_numbers`、`pdf_to_images`、`images_to_pdf`、`pdf_ocr`，另有處理較久轉換的 `job_status`、`job_cancel` 與 `job_list`，先把檔案放上伺服器的 `store_file` / `create_upload`，以及依序執行多個工具的 `pipeline`。每個單檔工具都接收同一組 `file_content` / `file_name` / `mime_type` 參數，因此會把上傳檔案以 base64 注入的 host 對它們都適用，也可以改給先前結果的 `file_id`，或是下載檔案用的 `url`；`pdf_merge` 與 `images_to_pdf` 則接收 `files`：一個 `{file_content, file_name}`、`{file_id}` 或 `{url}` 的清單。
- **PDF 頁面工具。** 依序合併多個 PDF，每個檔案一個書籤；刪除頁面；重排頁序（每頁都必須列出一次，不會不小心遺失頁面）；加上文字或圖片浮水印（置中、對角線或平鋪，可設透明度、顏色與角度）；加上頁碼（`{page} / {total}`）、頁首與頁尾。浮水印與頁碼依讀者看到的方向擺正，頁面大小不一或有旋轉的頁面也一樣；中文以內嵌字型繪製。
- **可搜尋的 PDF。** `pdf_ocr` 在掃描頁加上看不見的文字層，之後就能搜尋與複製：支援繁體中文、簡體中文與英文，每次最多 100 頁掃描頁。頁面看起來和原本一樣，回覆會列出沒有找到文字的頁面。
- **PDF 壓縮、密碼與中繼資料。** `pdf_compress` 縮小 PDF（無損重整，或在 `balanced` / `small` 等級把圖片降解析度並重新編碼），並回報前後大小；`pdf_protect` 以 AES-256 設定開啟密碼，以及／或由擁有者密碼保護的權限（列印、複製、修改、註解、填寫表單）；`pdf_unlock` 憑密碼移除它們；`pdf_metadata` 回報 Info、XMP、加密、腳本與附件；`pdf_strip_metadata` 移除它們。
- **六個引擎，依 fidelity 挑選。** LibreOffice 負責版面保真的 Office ↔ PDF，Pandoc 負責保留結構的文字格式，[firecrawl-anydoc](https://pypi.org/project/firecrawl-anydoc/) 負責快速的文件 → Markdown 抽取，Tesseract 負責 OCR（表格逐列讀、分欄文章逐欄讀），Pillow 負責圖片，另有一個輕量文字引擎處理 JSON / XML / TSV。缺少的引擎會在啟動時停用對應路徑，而不是在請求時才失敗。
- **多跳規劃，並說明代價。** 沒有引擎能直接把 A 轉成 B 時，registry 會搜尋最多三跳的路徑並依 fidelity 排序。有損的跳預設允許，但會在結果中標記，讓模型轉告使用者；傳 `allow_quality_loss=false` 則拒絕任何會失去版面的路徑。
- **沒有檔名也能偵測格式。** 副檔名 → MIME → 容器內部檢查（ZIP 目錄 / OLE2 stream）→ 檔頭魔數。十六種格式在完全沒有檔名與 MIME type 的情況下仍能正確辨識。
- **文件無法往外伸手。** 轉檔絕不讀取文件指向的本機檔案或網址，LibreOffice 也絕不執行巨集。
- **標準化認證，需要時再開。** 搭配 MCP Gate 時，Bearer token 依 MCP Gate 的 JWKS 驗證（issuer、audience、可選的 scope）；伺服器發布 `/.well-known/oauth-protected-resource/mcp`，讓支援 OAuth 的 client 找到登入入口。開啟選用的 revocation feed 後，在 MCP Gate 撤銷的 token 會在一個輪詢間隔內（預設 30 秒）於此失效。開啟選用的 tool policy（`MORPHYARD_TOOL_POLICY_ENABLED=true`）後，只有管理員在 MCP Gate 核准的 tool 會列出、能呼叫，MCP Gate 的存取規則與配額會套用到每個 token，缺少 scope 的呼叫會收到 HTTP 403 追加授權要求，每次呼叫也會回報給 MCP Gate（不含參數）；見 [Tool 核准、存取規則與配額](docs/configuration.zh-TW.md#tool-核准存取規則與配額)。
- **結果以下載連結回傳。** 每個結果檔案都會在伺服器上保留一小時（可調整，最多一天），回覆附上有期限的簽章連結與 `file_id`，任何工具都能拿 `file_id` 當輸入，因此多步驟的工作（轉檔 → 浮水印 → 壓縮）不必把檔案再送回模型。10 MB 以內的結果仍會同時內嵌回傳（`auto`），會把內嵌檔案轉成 artifact 的 host 照常運作；更大的只給連結。每人與整體都有上限，滿了就拒絕新檔案，而不是刪掉尚未過期的檔案。見 [docs/configuration.zh-TW.md](docs/configuration.zh-TW.md#暫存檔案與下載連結)。
- **較久的轉換以工作執行。** 每次呼叫都在 20 秒內回覆：超過這個時間的轉換（例如 300 頁的文件轉 PDF）會回傳 `job_id` 並繼續執行，用 `job_status` 取得結果、`job_cancel` 停止它（連同 LibreOffice 的程序）、`job_list` 列出你的工作。只有啟動工作的人看得到它；每人與整體都有上限；client 要求時會送出進度通知。工作只存在記憶體中，重新啟動就會遺失。見[工作](docs/configuration.zh-TW.md#工作)。
- **以網址提供檔案，並防範 SSRF。** 給工具 `url` 而不是檔案本身，Morphyard 會自行下載，而且只連公開位址：主機解析出的每個位址都要檢查，連線直接連到檢查過的位址（DNS rebinding 無法換掉它），每一次轉址都重新檢查，大小與時間也都有上限。`MORPHYARD_URL_ALLOW` 可以開放指定的區網主機。見[網址輸入](docs/configuration.zh-TW.md#網址輸入)。
- **管線。** `pipeline` 在伺服器上把最多 10 個工具依序執行，作為一次呼叫：合併 → 壓縮 → 浮水印得到一個 PDF，分割 → 旋轉會旋轉每個分割出的檔案，對 20 個檔案跑同一個工具就是批次處理。中間檔案留在伺服器上，只回傳最後的檔案，以連結或一個 ZIP 提供。所有步驟都會在執行前先檢查，錯誤會指出是哪一步。整條管線是一個工作，進度以步驟計算。見[管線](docs/tools.zh-TW.md#工具)。
- **一次呼叫多個檔案。** `pdf_merge` 與 `images_to_pdf` 一次最多接收 20 個檔案（合計 200 MB）。每次呼叫只能把上傳檔注入一個 `file_content` 的 host，可以先用 `store_file` 逐一存下每個上傳檔，它會回傳 `file_id`，模型再一次把所有 `file_id` 交出去。能送 HTTP 請求的 client 與腳本則可以向 `create_upload` 取得有簽章、只能用一次的上傳網址，用 `curl -T` 送出檔案內容，base64 完全不經過對話。見[一次呼叫多個檔案](docs/configuration.zh-TW.md#一次呼叫多個檔案與上傳)。
- **到處都能跑。** 一個內建所有引擎的 Docker image，或直接 `uv run`。

支援：pdf、docx、doc、odt、rtf、epub；xlsx、xls、ods、csv、tsv；pptx、ppt、odp；md、html、txt、rst、tex、json、xml；png、jpg、webp、gif、bmp、tiff。完整的工具與格式表在 [docs/tools.zh-TW.md](docs/tools.zh-TW.md)。

## 快速開始

一個指令就能用，不需要帳號，也不需要其他服務。image 內建所有引擎與字型：

```bash
docker run -d --name morphyard -p 127.0.0.1:5055:5055 -v morphyard-data:/app/data \
  -e AUTH_ENABLED=false tonyhuang1101/morphyard:latest
```

- **用瀏覽器：** 開啟 `http://127.0.0.1:5055`，拖入檔案，選一個工具。
- **用 AI 助理：** 連到 `http://127.0.0.1:5055/mcp`，再請它轉檔，例如「把這個 DOCX 轉成 PDF」。

  ```bash
  claude mcp add --transport http morphyard http://127.0.0.1:5055/mcp
  ```

**`AUTH_ENABLED=false` 代表不用登入：連得到這個 port 的人，都能使用網頁和 `/mcp`。** 上面的指令只開放給你自己的電腦。如果要讓信任網路裡的其他電腦使用，請對外開放 port，並設定他們使用的網址，下載連結才會正確：

```bash
docker run -d --name morphyard -p 5055:5055 -v morphyard-data:/app/data \
  -e AUTH_ENABLED=false -e MORPHYARD_BASE_URL=http://<這台電腦的位址>:5055 \
  tonyhuang1101/morphyard:latest
```

在網頁上，每個瀏覽器只看得到自己的檔案。不登入而使用 `/mcp` 時，所有人都算同一個使用者，共用工作與用量上限。不要把不需登入的伺服器放到網際網路上。

**`/mcp` 的金鑰。** 如果只想讓有金鑰的程式使用 `/mcp`，請產生一把金鑰，啟動 Morphyard 時帶入。連得到這個 port 的人仍然可以使用網頁；要關掉網頁，請加上 `-e MORPHYARD_WEB_ENABLED=false`。

```bash
export MORPHYARD_MCP_KEY=$(openssl rand -hex 32)
docker run -d --name morphyard -p 127.0.0.1:5055:5055 -v morphyard-data:/app/data \
  -e AUTH_ENABLED=false -e MORPHYARD_MCP_KEY tonyhuang1101/morphyard:latest
claude mcp add --transport http morphyard http://127.0.0.1:5055/mcp \
  --header "Authorization: Bearer $MORPHYARD_MCP_KEY"
```

## 用 MCP Gate 登入

有多人使用，或要決定誰能用哪些工具時，請加上 [MCP Gate](https://github.com/xianhong1208/MCP_Gate)。認證預設就是開啟的，不要設定 `AUTH_ENABLED` 即可。

1. **啟動 MCP Gate，並把 Morphyard 註冊為服務**：填入使用者連到 Morphyard 的 host 與 port，path 為 `/mcp`。MCP Gate 會由此推導 token 的 audience（`http://127.0.0.1:5055/mcp`），Morphyard 則從 `MORPHYARD_BASE_URL` 推導出同一個值，所以兩邊必須一致。
2. **啟動 Morphyard：**

   ```bash
   docker run -d --name morphyard -p 5055:5055 -v morphyard-data:/app/data \
     -e MCP_GATE_URL=http://mcp-gate:4568 -e MORPHYARD_BASE_URL=http://127.0.0.1:5055 \
     tonyhuang1101/morphyard:latest
   ```

   `MCP_GATE_URL` 是 MCP Gate 自己的網址（它的 issuer），容器必須連得到。
3. **連接 client**：從 MCP Gate 的服務頁面複製設定片段，或手動設定：

   ```bash
   # Claude Code（OAuth：第一次使用時透過 MCP Gate 登入）
   claude mcp add --transport http morphyard http://127.0.0.1:5055/mcp

   # 任何 client，使用 MCP Gate 簽發的個人存取 token
   claude mcp add --transport http morphyard http://127.0.0.1:5055/mcp \
     --header "Authorization: Bearer <token>"
   ```

這時使用網頁也要登入。如果想讓網頁不用登入、只有 `/mcp` 要求 token，請加上 `-e MORPHYARD_WEB_SIGN_IN=off`。三種組合的比較見[誰可以使用](docs/configuration.zh-TW.md#誰可以使用)。

確認設定：

```bash
curl -s http://127.0.0.1:5055/.well-known/oauth-protected-resource/mcp   # 指向 MCP Gate
curl -i -X POST http://127.0.0.1:5055/mcp                                 # 沒有 token 時回 401
```

## 關於 Docker image

[`tonyhuang1101/morphyard`](https://hub.docker.com/r/tonyhuang1101/morphyard) 支援 amd64 與 arm64，從 1.5.0 起每個版本一個 tag。`/app/data` volume 讓暫存檔案與下載連結的簽章金鑰在重建容器後仍然保留。想自己 build，在 checkout 裡執行 `docker build -t morphyard .`。

從 1.5.1 起，容器裡的伺服器改用一般使用者 `morphyard`（uid 10001）執行，不再是 root。1.5.0 留下的 volume 可以直接沿用，啟動時會自動把檔案改為該使用者所有。bind mount、`--user` 與 Kubernetes 的用法見 [Docker 使用者](docs/configuration.zh-TW.md#docker-使用者)。

## 不使用 Docker

**前置需求：** Python 3.13+ 與 [uv](https://docs.astral.sh/uv/)。Python 引擎（`firecrawl-anydoc`、`pypdf`、`pikepdf`、`pillow`）由 `uv sync` 安裝；其餘為系統套件：

```bash
# Debian / Ubuntu
sudo apt-get install -y libreoffice-writer libreoffice-calc libreoffice-impress \
                        pandoc tesseract-ocr tesseract-ocr-chi-tra tesseract-ocr-chi-sim \
                        tesseract-ocr-eng poppler-utils fonts-noto-cjk fonts-dejavu-core
```

`fonts-noto-cjk` 不可省略：少了它，LibreOffice 產出的 PDF 中 CJK 文字會變成 `□□□`，而且回報成功。Tesseract 語言包同樣不可省略 —— 缺少語言包會讓 Tesseract 直接無法啟動，而不是降級處理。

```bash
git clone https://github.com/xianhong1208/morphyard.git
cd morphyard
uv sync
```

接著啟動。可以像上面的快速開始一樣關閉認證，也可以搭配 MCP Gate：

```bash
AUTH_ENABLED=false uv run python main.py

cp .env.example .env          # 搭配 MCP Gate 時，在這裡設定它和你自己的網址
uv run python main.py
```

啟動日誌會列出可用的引擎。網頁在 `http://127.0.0.1:5055/`，REST API 的說明在 `/docs`。所有設定見 [docs/configuration.zh-TW.md](docs/configuration.zh-TW.md)，協定 smoke test 見 [docs/development.zh-TW.md](docs/development.zh-TW.md)。

## 文件

| 文件 | 內容 |
|---|---|
| [工具與格式](docs/tools.zh-TW.md) | 各工具、支援的格式、一次轉換如何執行、已知限制 |
| [設定](docs/configuration.zh-TW.md) | 環境變數、同時轉換、MCP Gate revocation feed、tool 核准與存取規則 |
| [架構](docs/architecture.md)（英文） | 模組配置、引擎與 fidelity、格式偵測、轉換規劃、測試分層 |
| [開發](docs/development.zh-TW.md) | 準備環境、三層測試、CI、如何貢獻 |
| [發展路線圖](ROADMAP.zh-TW.md) | 已發布與接下來的內容 |
| [Changelog](CHANGELOG.md) | 每個版本的變更 |

## 貢獻

歡迎回報問題與提交 pull request。pull request 請開到 `dev`；開之前先執行 `uv run ruff check .` 與 `uv run pytest`。詳見 [docs/development.zh-TW.md](docs/development.zh-TW.md)。

## 授權

[MIT](LICENSE)

### 第三方授權

Morphyard 本身的程式碼是 MIT,且不使用任何 AGPL 函式庫(不用 PyMuPDF、不用 Ghostscript)。轉檔引擎都以
獨立程式的方式執行;Docker 映像原封不動地附帶它們,各依其授權:LibreOffice(MPL-2.0)、
Pandoc(GPL-2.0-or-later)、Poppler 工具(GPL)、Tesseract(Apache-2.0)與 Noto CJK 字型
(SIL OFL 1.1)。用來製作可搜尋 PDF 的 OCRmyPDF(MPL-2.0)也以獨立程式執行;它是 Python 套件,附帶 fpdf2 與
img2pdf(LGPL-3.0)以及 pypdfium2(Apache-2.0 / BSD-3-Clause)。這些授權規範的是工具本身,不是你用它們轉出來的檔案。PDF 頁面工具以 reportlab(BSD)
繪製文字,並內嵌 DejaVu Sans(Bitstream Vera 授權)與 Droid Sans Fallback(Apache-2.0)的子集,
兩者都允許內嵌。用於 PDF 壓縮、加密與中繼資料的 Python 函式庫 pikepdf(MPL-2.0)
內含 qpdf(Apache-2.0)。

網頁應用程式的建置結果包含 React（MIT）與字型 Overpass（SIL OFL 1.1），授權全文可在伺服器的 `/licences.txt` 查看。

Docker image 裡的引擎與字型都是 Debian 套件，授權全文在 `/usr/share/doc/<套件>/copyright`，原始碼可從
[Debian](https://www.debian.org/distrib/packages) 取得（[舊版本](https://snapshot.debian.org/)）。
