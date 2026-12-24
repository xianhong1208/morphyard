# 設定

[English](configuration.md) · [README](../README.zh-TW.md)

所有設定都在 [`config/config.yaml`](../config/config.yaml)，以 `${VAR:-default}` 讀取環境變數。[`.env.example`](../.env.example) 列出了這些變數：

| 變數 | 預設值 | 說明 |
|---|---|---|
| `SERVER_HOST` / `SERVER_PORT` | `0.0.0.0` / `5055` | 綁定位址。 |
| `MCP_GATE_URL` | `http://localhost:4568` | 簽發 token 的 MCP Gate（`auth.issuer`）。`AUTH_ENABLED=false` 時不會用到。 |
| `MORPHYARD_BASE_URL` | `http://127.0.0.1:5055` | 本伺服器對外的位址。token 的 audience 為 `<MORPHYARD_BASE_URL>/mcp`，必須等於在 MCP Gate 註冊的服務；也會出現在 protected-resource metadata 中。 |
| `AUTH_ENABLED` | `true` | `true`：使用者與 client 用 MCP Gate 登入。`false`：Morphyard 獨立使用，不需登入。見[誰可以使用](#誰可以使用)。 |
| `MORPHYARD_MCP_KEY` | 空白 | 搭配 `AUTH_ENABLED=false`：設定後，使用 `/mcp` 需要這把金鑰。至少 16 個字元，可用英文字母、數字與 `- . _ ~ + /`。見 [/mcp 的金鑰](#mcp-的金鑰)。 |
| `MAX_INPUT_MB` | `50` | 單檔上限；同時提高 MCP 傳輸層的 body 上限（×1.5）。 |
| `ENGINE_TIMEOUT` | 各引擎預設 | 每次引擎呼叫的秒數上限，套用到所有引擎。未設定時各引擎維持自己的上限：LibreOffice 180、Pandoc 120、OCR 300、可搜尋 PDF（`pdf_ocr`）900。 |
| `MORPHYARD_MAX_CONCURRENT_CONVERSIONS` | CPU 數，最多 8 | 同時執行的轉換數，所有引擎合計。見[同時轉換](#同時轉換)。 |
| `MORPHYARD_MAX_QUEUED_CONVERSIONS` | 上限的 4 倍 | 最多還能有幾個請求排隊等空位；`0` 表示所有空位都被占用時立即拒絕。 |
| `MORPHYARD_QUEUE_TIMEOUT` | `30` | 請求等待空位的秒數上限，超過即以「忙碌」拒絕。MCP 工具呼叫以工作執行，不受此限（見[工作](#工作)）。 |
| `MORPHYARD_DATA_DIR` | `./data` | 暫存檔案與自動產生的連結簽章金鑰。見[暫存檔案與下載連結](#暫存檔案與下載連結)。 |
| `MORPHYARD_PUBLIC_URL` | `MORPHYARD_BASE_URL` | 下載連結指向的位址。 |
| `MORPHYARD_SIGNING_KEY` | 自動產生 | 簽署下載連結的金鑰。 |
| `MORPHYARD_FILE_TTL_SEC` | `3600` | 檔案保留的秒數（最多 86400）。 |
| `MORPHYARD_STORE_MAX_MB` / `MORPHYARD_STORE_OWNER_MAX_MB` | `2048` / `512` | 暫存上限：整體、每人。 |
| `MORPHYARD_RESULT_DELIVERY` / `MORPHYARD_INLINE_MAX_MB` | `auto` / `10` | 工具回傳檔案的方式，見[回傳方式](#回傳方式)。 |
| `MORPHYARD_JOB_WAIT_SEC` | `20` | 一次呼叫等待轉換完成的秒數，超過就改回傳工作 id；也是 `job_status` 最長的等待時間（最多 120）。見[工作](#工作)。 |
| `MORPHYARD_MAX_JOBS_PER_OWNER` / `MORPHYARD_MAX_JOBS` | `5` / `64` | 同時排隊或執行中的工作數：每人、整台伺服器。 |
| `MORPHYARD_JOB_MAX_SEC` | `1800` | 工作執行超過這麼多秒（含排隊時間）就停止。 |
| `MORPHYARD_URL_FETCH` | `true` | 工具可用 `url` 接收檔案；`false` 會拒絕所有網址。見[網址輸入](#網址輸入)。 |
| `MORPHYARD_URL_ALLOW` / `MORPHYARD_URL_DENY` | 空白 | 以逗號分隔的網段（CIDR）與完整主機名稱：允許下載的區網主機，以及一律拒絕的主機（拒絕優先）。 |
| `MORPHYARD_URL_TIMEOUT_SEC` | `60` | 一次下載（含轉址）的總秒數，最多 600。 |
| `MORPHYARD_TOOL_POLICY_ENABLED` | `false` | MCP Gate 的 tool 核准、存取規則、配額與呼叫回報。見 [Tool 核准、存取規則與配額](#tool-核准存取規則與配額)。 |
| `MORPHYARD_WEB_ENABLED` | `true` | 網頁應用程式：頁面和它的 API（`/api/web`）。見[網頁應用程式](#網頁應用程式)。 |
| `MORPHYARD_WEB_SIGN_IN` | `auto` | `auto`：`AUTH_ENABLED=true` 時，使用網頁要先用 MCP Gate 登入。`off`：使用網頁不需登入。 |
| `LOG_LEVEL` | `INFO` | 終端機輸出的等級；`logs/` 裡的檔案一律包含 DEBUG，用量由 `config/config.yaml` 的 `logging.max_size`（10 MB）與 `logging.backup_count`（3）限制，更舊的檔案會自動刪除。兩者都不會寫入檔案內容、密碼、文件文字或簽章連結，工具參數只記名稱、格式、數字與長度。 |

YAML 中的 `auth.required_scopes` 可要求每個 token 都必須帶有某個 scope（例如 `mcp:tools:invoke`）；`auth.audience` 則可在註冊的 resource URI 不是 `<base_url>/mcp` 的少數情況下覆寫推導值。

## 誰可以使用

| 設定 | 網頁 | `/mcp` | 需要 MCP Gate |
|---|---|---|---|
| `AUTH_ENABLED=false` | 連得到伺服器的人 | 連得到伺服器的人 | 否 |
| `AUTH_ENABLED=false` 加上 `MORPHYARD_MCP_KEY` | 連得到伺服器的人 | 需要金鑰 | 否 |
| `AUTH_ENABLED=true` 加上 `MORPHYARD_WEB_SIGN_IN=off` | 連得到伺服器的人 | 需要 token | 是 |
| `AUTH_ENABLED=true`（預設） | 登入後 | 需要 token | 是 |

**不需登入時，網路是唯一的保護。** 請只把 port 開放給自己的電腦（Docker 用 `-p 127.0.0.1:5055:5055`，不用 Docker 時設 `SERVER_HOST=127.0.0.1`），或只在信任的網路上開放。

- **檔案：** 在網頁上，每個瀏覽器只看得到自己的檔案和工作。沒有 token 而使用 `/mcp` 時，所有人都算同一個使用者，共用工作、暫存檔案和每人的上限。
- **名稱：** 不需登入的部分，只接受以 IP 位址、本機名稱（`localhost`、不含點的名稱，或結尾是 `.local`、`.internal`、`.home.arpa` 的名稱），以及 `MORPHYARD_BASE_URL` 和 `MORPHYARD_PUBLIC_URL` 裡的名稱連線，其他名稱會得到 `421 host_not_allowed`。這可以避免別的網站把自己的網域指向你的伺服器，再透過你的瀏覽器使用它。`/health` 接受任何名稱。如果你用 `morphyard.example.com` 這類名稱開啟 Morphyard，請把 `MORPHYARD_BASE_URL` 設成它。

### /mcp 的金鑰

不使用 MCP Gate 時，可以用 `MORPHYARD_MCP_KEY` 設定一把金鑰保護 `/mcp`。請用 `openssl rand -hex 32` 產生。client 以 `Authorization: Bearer <金鑰>` 送出；沒有金鑰時，`/mcp` 會回覆 `401`。

- **只保護 `/mcp`。** 連得到伺服器的人仍然可以在網頁轉檔。`MORPHYARD_WEB_ENABLED=false` 會關掉網頁。
- **有金鑰的人都算同一個人：** 共用工作、暫存檔案與每人的上限。有多人使用，或要決定誰能用哪些工具時，請使用 MCP Gate。
- **金鑰在 `http` 上以明文傳送。** 在不信任的網路上，請把 Morphyard 放在提供 `https` 的 proxy 後面。
- **更換金鑰：** 設定新的值並重新啟動。舊金鑰會失效，暫存檔案會保留。
- 設定金鑰後，`/mcp` 接受任何主機名稱。上面的名稱規則對網頁仍然有效。
- 以下情況 Morphyard 不會啟動：設定了金鑰但 `AUTH_ENABLED` 是 `true`、金鑰太短，或把金鑰直接寫在 `config/config.yaml` 而不是環境變數。

## 同時轉換

每個轉換在整個執行期間（多段路徑的每一段都算在內）占用一個空位，不論由哪個引擎處理：LibreOffice、Pandoc、Tesseract、Poppler 或內建引擎。所有引擎共用一個上限，而不是各自一個，因為它們都在搶同樣的 CPU 與記憶體，而且一個請求會依序使用它的引擎；一個空位同時最多只有一個引擎程序。`list_supported_conversions` 與 `inspect_document` 不占空位。

請求遇到空位全滿時，會進入先進先出的佇列等待。若已有 `MORPHYARD_MAX_QUEUED_CONVERSIONS` 個請求在等，就會立刻被拒絕。MCP 工具呼叫以[工作](#工作)執行，在佇列中需要等多久就等多久（最多 `MORPHYARD_JOB_MAX_SEC`）；`MORPHYARD_QUEUE_TIMEOUT` 只適用於轉換服務的其他呼叫者。拒絕是一個 MCP 工具錯誤，說明伺服器忙碌、尚未開始任何轉換，並請在幾秒後以相同參數重試（若經由 HTTP 則是 `503` 加上 `Retry-After` header）。`GET /health` 的 `conversions` 顯示目前狀態：`running`、`queued` 與三個上限。

預設上限是此程序可用的 CPU 數，最多 8，因為 LibreOffice 與 Tesseract 每個都要數百 MB，記憶體通常比 CPU 先用完。記憶體充足的大機器可以調高，小機器則調低。每個排隊中的請求都把上傳的檔案留在記憶體中（最多 `MAX_INPUT_MB`），佇列長度限制的就是這部分。上限以伺服器程序為單位：有多個 worker 或副本時，各自有自己的上限。

## 工作

每個會轉換的工具（除了 `list_supported_conversions`、`inspect_document` 與 `pdf_metadata`）都以**工作**（job）執行。呼叫最多等待 `MORPHYARD_JOB_WAIT_SEC`（20 秒）：

- **時間內完成：** 回覆和這個工具一向的回覆完全相同，也不留下任何工作紀錄。大多數轉換只要幾秒，因此大多數 host 根本不會看到工作。
- **還在執行：** 回覆是一段文字，帶工作 id 與查詢方式，例如
  `Still working on convert_document (job_id j_…): running for 20.1 s. Call job_status with job_id "j_…" to get the result; …`。
  轉換會在伺服器上繼續進行。

三個工具可以操作工作：

| 工具 | 用途 |
|---|---|
| `job_status(job_id, wait_sec=20)` | 等到工作完成（最多 `MORPHYARD_JOB_WAIT_SEC`），回傳原本工具會回傳的內容：依[回傳方式](#回傳方式)給檔案與連結、文字，或同樣的錯誤。還在執行就再回一次同樣的說明。工作完成後可以重複呼叫。 |
| `job_cancel(job_id)` | 停止排隊中或執行中的工作：結束它的引擎程序（LibreOffice 與它啟動的程序、Pandoc、Tesseract、Poppler），空位交給佇列中的下一個工作，不保留任何結果。 |
| `job_list()` | 你的工作，新的在前：id、工具、狀態（`queued`、`running`、`completed`、`failed`、`cancelled`）、秒數、佇列位置、最後的進度訊息。 |

為什麼是 20 秒：client 不會無限等待（Claude Code 約 120 秒後把呼叫移到背景，之後就丟掉進度；Cursor 的遠端呼叫約 300 秒後失敗），20 秒內回覆就不會碰到這些限制。請求帶有 `_meta.progressToken` 時，進度會以 MCP `notifications/progress` 送出（佇列位置、開始、引擎的步驟），原本的呼叫與 `job_status` 都會送，但沒有任何功能依賴它：很少 client 會顯示。

規則：

- **工作屬於啟動它的人**（token 的 `sub`；沒有驗證時所有人視為同一人）。別人的工作 id 在三個工具中得到的回答，都和不存在的 id 一樣是「未知的工作」。
- **上限：** 每人同時最多 `MORPHYARD_MAX_JOBS_PER_OWNER`（5）個排隊或執行中的工作，整台伺服器 `MORPHYARD_MAX_JOBS`（64）個；超過任一個，呼叫會立刻被拒絕，不會開始任何轉換。沒有驗證時所有人共用每人上限。轉換佇列本身的上限依然有效：會排在第 `MORPHYARD_MAX_QUEUED_CONVERSIONS` + 1 位的工作會被拒絕（伺服器忙碌）。
- **時間上限：** 工作執行 `MORPHYARD_JOB_MAX_SEC`（30 分鐘，含排隊）後停止。
- **保留時間與檔案相同：** 完成的工作連同結果保留 `MORPHYARD_FILE_TTL_SEC`。呼叫者離開後才完成的工作，不論哪種回傳方式（包括 `inline`），結果檔案都放在[暫存區](#暫存檔案與下載連結)（沒有其他地方可放）；`job_status` 再依回傳方式回傳。
- **工作只存在記憶體中。** 重新啟動會失去所有工作：執行中的會停止（引擎隨伺服器結束），所有 id 的 `job_status` 都回答「未知」。已保留的檔案會留到過期，連結照常可用。重新啟動後請再執行一次工具。
- **請求被取消：** 若 MCP client 在拿到工作 id 之前就取消呼叫，工作也會一併取消（沒有人持有它的 id）。id 一旦交出，就只有 `job_cancel` 能停止它。

`GET /health` 的 `jobs` 顯示執行中、排隊中、保留中的數量與上限。

## 暫存檔案與下載連結

Morphyard 會把每個結果檔案在伺服器上保留一小段時間，並發出有簽章的下載連結，讓大型結果不必以 base64 塞進模型的上下文，下一個工具也能用 `file_id` 取用它，不必再傳一次檔案內容。

連結的樣子是 `<MORPHYARD_PUBLIC_URL>/files/<檔案 id>/<檔名>?exp=<unix 時間>&sig=<簽章>`。**任何拿到連結的人，在到期前都能下載**，和 S3 預簽網址一樣：只有擁有者的工具呼叫會拿到連結，擁有者檢查就發生在那裡。連結在 `exp` 到期或檔案被刪除時失效，以先到者為準。錯誤、過期或被竄改的連結，以及已不存在的檔案，都回同樣的 `404`，因此連結不會透露檔案是否曾經存在。下載一律以附件提供，並帶 `X-Content-Type-Options: nosniff`、`Cache-Control: private, no-store`、`Referrer-Policy: no-referrer` 與 `Content-Security-Policy: sandbox`，HTML 結果不會在本伺服器上當成網頁執行。查詢字串（簽章）不會寫進日誌。

| 變數／設定 | 預設值 | 說明 |
|---|---|---|
| `MORPHYARD_DATA_DIR`（`files.data_dir`） | `./data` | 暫存區在 `<data_dir>/store`，自動產生的金鑰在 `<data_dir>/.signing_key`。Docker 映像在 `/app/data` 宣告了 volume。 |
| `MORPHYARD_PUBLIC_URL`（`files.public_url`） | `MORPHYARD_BASE_URL` | 使用者的瀏覽器與 agent 連到本伺服器的位址。MCP 位址是內部位址時（reverse proxy 後面或區網名稱）請設定。若它是 loopback 位址而伺服器監聽所有介面，啟動時會警告。 |
| `MORPHYARD_SIGNING_KEY`（`files.signing_key`） | 自動產生 | 至少 32 個字元（`openssl rand -hex 32`）。未設定時，第一次啟動會產生 32 個隨機位元組存到 `<data_dir>/.signing_key`（權限 600）。YAML 中必須維持 `${ENV_VAR}` 參照；寫死的值會拒絕啟動。金鑰檔讀不出來或太短也會拒絕啟動，絕不會悄悄換掉。 |
| `MORPHYARD_FILE_TTL_SEC`（`files.ttl_sec`） | `3600` | 檔案保留多久，最多 86400（24 小時）。工具可以要求更短，不能更長。 |
| `MORPHYARD_STORE_MAX_MB`（`files.max_total_mb`） | `2048` | 整個暫存區。 |
| `MORPHYARD_STORE_OWNER_MAX_MB`（`files.max_per_owner_mb`） | `512` | 每人（token 的 `sub`；關閉驗證時所有人算同一人）。 |
| `files.sweep_interval_sec` | `60` | 每隔這麼久、以及啟動時，刪除過期檔案。 |
| `MORPHYARD_RESULT_DELIVERY`（`files.result_delivery`） | `auto` | 工具回傳檔案的方式：`auto`、`inline`、`both` 或 `link`，見[回傳方式](#回傳方式)。 |
| `MORPHYARD_INLINE_MAX_MB`（`files.inline_max_mb`） | `10` | `auto` 的門檻。 |

**暫存區滿了**時，新檔案會被拒絕，錯誤為 `storage_full` 並說明何時可重試；會先清掉過期檔案，但絕不刪除尚未過期的檔案來騰出空間，因此已發出的連結在標示的到期時間前都有效。每個檔案放在 `<store>/<擁有者的 sha256>/<檔案 id>/`（磁碟上沒有原始身分），先寫到暫存名稱再改名，當機也不會留下半個檔案。

**重新啟動**會保留未過期的檔案與它們的連結。請把金鑰（`.signing_key` 或 `MORPHYARD_SIGNING_KEY`）和暫存區一起保留：若有檔案時金鑰遺失或變更，這些連結已無法驗證，啟動時會刪除這些檔案並記錄警告。只遺失暫存區、金鑰還在，則只會少了檔案。已存檔案的索引放在記憶體中，所以一個暫存區屬於一個伺服器程序。

`GET /health` 的 `store` 顯示暫存區：`files`、`bytes`、`owners` 與上限——不含檔名或 id。

### 回傳方式

會產生檔案的工具，會把每個檔案放進暫存區（屬於呼叫者：token 的 `sub`；未啟用認證時為 `anonymous`），並回覆：

1. **文字：** 工具原本的摘要，接著每個檔案一行，列出檔名、大小、`file_id` 與下載網址，以及連結的到期時間。網址放在文字裡，是因為有些 client（包括 Claude Code）會忽略 `resource_link`。
2. **內嵌檔案：** 以 MCP embedded resource（base64）回傳，和 1.3 送出的區塊完全相同——是否附上依模式而定。
3. **每個檔案一個 `resource_link`：** `uri`（簽章網址）、`name`、`mimeType`、`size`，說明欄寫著到期時間與 `file_id`。

| 模式 | 內嵌檔案 | 連結 + `file_id` | 適用情況 |
|---|---|---|---|
| `auto`（預設） | 檔案不超過 `MORPHYARD_INLINE_MAX_MB`（10 MB）時附上 | 一律提供 | 會把內嵌檔案轉成 artifact（對話中的下載）的 host，日常大小的結果照常運作；大型結果不再塞滿模型的上下文：只回傳連結，文字也會說明檔案沒有附上。 |
| `inline` | 一律附上 | 不提供（不存任何檔案） | 與 1.3 完全相同，給完全無法使用連結的 host。結果不會保存，所以無法用 `file_id` 交給下一個工具；不論多大，每個結果都會經過上下文。 |
| `both` | 一律附上 | 一律提供 | 需要內嵌檔案、也想要連結的 host。大型結果佔用的上下文和 1.3 一樣多。 |
| `link` | 從不附上 | 一律提供 | 會讀連結的 client（或用瀏覽器下載的使用者）：回覆最小。只看得懂內嵌檔案的 host 就不會顯示下載。 |

`MORPHYARD_INLINE_MAX_MB` 以單一檔案計算：`pdf_split` 的結果可以小的部分內嵌、大的部分只給連結。base64 檔案在回覆中約佔原檔 1.33 倍，因此這個門檻是在「需要內嵌檔案的 host」與「模型上下文」之間取捨。

沒有檔案的回答（`inspect_document`、`extract_text`、`pdf_metadata`、`list_supported_conversions`，或「這個 PDF 沒有加密」）在任何模式下都不變。

暫存區放不下某個結果時，工具會回傳錯誤，說明是哪個上限、何時可以重試，而且這個結果的任何部分都不會留下（`pdf_split` 要嘛整組存好，要嘛完全不存）。結果本身就超過每人或整體上限時，會直接告知永遠放不下。

### 「Server-sent event exceeded the 1048576 byte limit」

這個錯誤來自 client。Python 版 MCP SDK（2.x）以及以它為基礎的 FastMCP，會拒收超過 1 MB 的單筆事件，而內嵌檔案的回覆可能就是一筆很大的事件。較慢的轉換和 pipeline 會用這種方式回覆，所以超過約 0.75 MB 的內嵌結果可能失敗，較快的工具卻正常。Claude Code 可以正常接收（以 5 MB 的事件測試過）。

兩邊擇一調整即可：

- **調整 client**（保留內嵌檔案）：調高或取消限制。

  ```python
  from fastmcp import Client
  from fastmcp.client.transports import StreamableHttpTransport

  client = Client(StreamableHttpTransport("http://localhost:5055/mcp", max_sse_event_size=None))
  ```

  `None` 表示不限制，填數字則是位元組數。只用 MCP SDK 時，把同一個參數傳給 `streamable_http_client`。
- **調整伺服器**（影響所有 client）：設定 `MORPHYARD_INLINE_MAX_MB=0.7`，較大的檔案就只給連結。這個門檻以單一檔案計算，所以一次回傳好幾個小檔時，加起來仍可能超過 1 MB；改用 `MORPHYARD_RESULT_DELIVERY=link` 可以一併避免。只看得懂內嵌檔案的 host，不會顯示改以連結回傳的檔案。

### 用 file_id 串接工具

每個接收檔案的工具都可以用 `file_id` 取代 `file_content`（`pdf_merge` 的項目也可以用 `{file_id}` 取代 `{file_content, file_name}`）。檔案直接從暫存區讀取，因此多步驟的工作不會把結果再送回模型：

```python
r1 = await client.call_tool("convert_document", {"file_content": md, "file_name": "report.md",
                                                 "target_format": "pdf", "output_name": "report"})
# r1 的文字："- report.pdf (20.8 KB, file_id f_o2UZ…): http://…/files/f_o2UZ…/report.pdf?exp=…&sig=…"
r2 = await client.call_tool("pdf_watermark", {"text": "DRAFT", "file_id": "f_o2UZ…"})
r3 = await client.call_tool("pdf_compress", {"file_id": "<r2 的 file_id>"})
```

- `file_content`、`file_id` 與 `url` 三者只能給一個。空的 `file_id` 視為沒有給（注入上傳檔的 host 會把放參照的參數清空）。
- `file_id` 只有產生它的那個人能用，而且只到到期為止。不存在、已過期或屬於別人的 id 都得到同樣的回答，不會透露檔案是否存在。未啟用認證時，所有人都是同一個人（`anonymous`）。
- 給 `file_id` 時仍可另給 `file_name` / `mime_type`；沒給就用存檔時的名稱與類型。一般的 50 MB 輸入上限照樣適用。

## Docker 使用者

從 1.5.1 起，Docker image 裡的伺服器以使用者 `morphyard`（uid 與 gid 都是 10001）執行。容器啟動時仍是 root，但只用來把資料目錄（`MORPHYARD_DATA_DIR`，預設 `/app/data`）與 `/app/logs` 改為該使用者所有。

- **既有的 volume** 不必處理：1.5.0 以 root 寫入的檔案，會在第一次啟動時改變擁有者。之後要退回 1.5.0 也可以。
- **Bind mount**（`-v ./data:/app/data`）在主機上的擁有者也會跟著改變，請使用沒有放其他東西的資料夾。
- **自己掛載的檔案**（例如 `config.yaml`）必須讓 uid 10001 讀得到。屬於 root、權限 600 的檔案讀不到。
- **完全不使用 root**：`docker run --user 10001:10001`，也可以加上 `--cap-drop ALL`；Kubernetes 設定 `runAsNonRoot: true`、`runAsUser: 10001`、`fsGroup: 10001`。這種方式不會改變既有檔案的擁有者，所以 1.5.0 的 volume 要先不加 `--user` 啟動一次。
- **只加 `--cap-drop ALL`、沒有 `--user`** 時無法啟動，因為改變擁有者與切換使用者都需要那些權限。

## 網址輸入

每個接收檔案的工具也接收 `url`：Morphyard 會從這個 http 或 https 網址下載檔案（`pdf_merge` 的項目也可以給 `{url}`）。檔名取自伺服器的 `Content-Disposition`，沒有的話用網址路徑的最後一段，有給 `file_name` 則以它為準；格式判斷與其他輸入相同，一般的輸入大小上限（`MAX_INPUT_MB`）也適用。

```python
await client.call_tool("convert_document", {"url": "https://example.org/report.docx",
                                            "target_format": "pdf", "output_name": "report"})
```

會替呼叫者去抓指定網址的伺服器，可能被利用來存取只有伺服器才連得到的地方（伺服器端請求偽造，SSRF）。因此 Morphyard 預設**只連公開位址**：

- **只接受 http 與 https。** `file:`、`ftp:`、`gopher:`、`data:` 等一律拒絕，網址裡帶帳號密碼（`user:pass@host`）的也拒絕；不會送出任何帳密、cookie，也不經過 proxy。
- **每個位址都必須是公開位址。** 主機名稱解析出的位址只要有一個是 loopback、私有網段（10/8、172.16/12、192.168/16、fc00::/7）、link-local（169.254/16，雲端 metadata 就在這裡；fe80::/10）、電信級 NAT（100.64/10）、效能測試、保留、多播或 `0.0.0.0`，整個網址就會被拒絕。內含 IPv4 位址的 IPv6 位址（`::ffff:127.0.0.1`、6to4、NAT64）以其中的 IPv4 位址判斷。`2130706433`、`0177.0.0.1`、`0x7f.1` 這類寫法會先解析成實際位址，再一樣拒絕。
- **連線直接連到檢查過的位址。** 每條連線只解析一次名稱，之後不再查詢，所以檢查與連線之間 DNS 回應改變（DNS rebinding）也換不到別的位址。TLS 仍以主機名稱檢查憑證。
- **轉址**由 Morphyard 自己處理，最多 5 次，每一次都和第一個網址一樣重新檢查；從 https 轉到 http 一律拒絕。
- **大小與時間。** `Content-Length` 超過上限就在讀取前拒絕；內容一邊接收一邊計算大小，而且是 gzip 或 deflate 解壓縮之後的大小，所以壓縮炸彈到上限就會停止（其他編碼一律拒絕）。連線上限 10 秒、15 秒沒有收到資料就停止，整次下載則以 `MORPHYARD_URL_TIMEOUT_SEC`（60 秒）為限。
- **本機的下載連結。** 這台伺服器自己的下載連結（`<MORPHYARD_PUBLIC_URL>/files/…`）會在檢查簽章後直接從暫存區讀取，不會真的去下載；過期或被改過的連結會被拒絕。和連結本身一樣，持有連結的人都能使用。
- **紀錄**只寫網址的 scheme、主機與連接埠，不寫路徑與查詢字串（預先簽章的網址會把密鑰放在那裡）。

伺服器在區網時，可以用 `MORPHYARD_URL_ALLOW` 開放指定主機：`MORPHYARD_URL_ALLOW=192.168.1.0/24,nas.lan` 允許連到這個網段以及名為 `nas.lan` 的主機（名稱須完全相符，解析出的位址不限）。開放的只有「必須是公開位址」這一條：scheme、帳密、轉址、大小與時間的限制照樣適用，`0.0.0.0` 與多播也永遠不會連。`MORPHYARD_URL_DENY` 的寫法相同，列出的一律拒絕，公開位址也一樣；拒絕優先於允許。允許 `127.0.0.0/8` 等於讓網址能連到 Morphyard 所在機器上的服務，請先想清楚再開。proxy 會讓位址檢查失效，所以不論 `HTTP_PROXY` 怎麼設都不使用 proxy。

## 一次呼叫多個檔案與上傳

`pdf_merge`（2–20 個 PDF）與 `images_to_pdf`（1–20 張圖片，每張一頁）接收 `files`，清單中每個項目是一個檔案：

- `{"file_id": "f_…"}`：留在伺服器上的檔案（工具的結果、用 `store_file` 存下的檔案，或用 `create_upload` 上傳的檔案），或
- `{"file_content": "<base64>", "file_name": "a.pdf"}`：檔案本身，或
- `{"url": "https://…"}`：由 Morphyard 下載的檔案（見[網址輸入](#網址輸入)）。

每個項目只能給其中一種。有問題的項目會在讀取任何檔案之前就被拒絕，每個錯誤都會指出是哪一個項目（`File #2 in files (b.pdf): …`）。一次呼叫的檔案合計最多 200 MB；每個檔案仍受 50 MB 的輸入上限限制。`images_to_pdf` 也仍可改用 `file_content` / `file_id` 接收單張圖片或圖片 ZIP。

要把多個檔案放上伺服器、又不讓模型搬運 base64，有兩種方式：

**`store_file`：給每次呼叫只注入一個上傳檔的 host。** 很多 host 會把上傳的檔案放進工具的 `file_content` 參數，每次呼叫只放一個，所以模型無法在一次呼叫中把三個上傳檔交給 `pdf_merge`。`store_file` 透過同樣的 `file_content` / `file_name` / `mime_type` 參數接收一個檔案，原封不動保存，並回傳它的 `file_id`。模型對每個上傳檔各呼叫一次，再用所有 `file_id` 呼叫一次：

```text
store_file(file_content="[Uploaded Artifact: \"a.pdf\"]")  -> file_id f_A…
store_file(file_content="[Uploaded Artifact: \"b.pdf\"]")  -> file_id f_B…
pdf_merge(files=[{"file_id": "f_A…"}, {"file_id": "f_B…"}])
```

**`create_upload`：給能送 HTTP 請求的 client。** `create_upload(file_name, size_bytes?)` 會回傳一個 `file_id` 與一個有簽章的上傳網址：

```bash
curl -T scan.pdf 'https://morphyard.example/uploads/f_…?exp=…&max=…&sig=…'
# 201 {"file_id": "f_…", "name": "scan.pdf", "size": 48213, "sha256": "…", "expires_at": …}
```

- 這個網址在 15 分鐘內接受一次 `PUT`，內容是檔案的原始位元組（一般或 chunked 傳輸皆可），之後 `file_id` 就能當作輸入。網址只能用一次：上傳成功後再 `PUT` 會得到 409。被拒絕或中斷的上傳不會留下任何東西，網址在到期前可以再試。
- 網址本身就是唯一的憑證，和下載連結一樣：拿到網址的人就能送檔案。檔案一律屬於建立網址的那個人；其他人無法使用它的 `file_id`。
- 上限是 `size_bytes`（有給的話）或 50 MB 的輸入上限。上限會先比對 `Content-Length`，讀取內容時再檢查一次，所以錯誤的 `Content-Length` 或 chunked 傳輸都無法繞過（413）。
- 上傳檔計入擁有者在暫存區的額度：放不下網址的上限時，`PUT` 會在讀取內容前得到 507 `storage_full`（若等較舊的檔案過期就有空間，會附 `Retry-After`）。
- 被竄改、已過期或不存在的網址都得到同樣的 404。查詢字串（簽章）不會出現在日誌裡。
- 尚未完成的上傳只存在記憶體中：重新啟動後就會遺失，網址會得到 404。上傳內容先寫到 `<MORPHYARD_DATA_DIR>/uploads/`，請求結束時刪除，啟動時也會清空。

兩種方式存下的檔案都和結果一樣保留（`MORPHYARD_FILE_TTL_SEC`），也計入相同的上限。

## Token 撤銷

Morphyard 以離線方式驗證 MCP Gate 的 token，因此預設情況下，在 MCP Gate 撤銷的 token 在這裡會一直有效到過期為止——而 personal access token 最長可活一年。開啟 **revocation feed** 後，Morphyard 會在背景輪詢 MCP Gate 的 `POST /oauth/revoked`（每 `poll_interval_sec` 秒，帶 jitter 與錯誤退避），在記憶體保存「已撤銷但尚未過期」的 `jti`，並對 `/mcp` 上的這些 token 回應 401 `invalid_token`。撤銷約在一個輪詢間隔內生效。

| 變數 / 設定 | 預設 | 說明 |
|---|---|---|
| `MORPHYARD_REVOCATION_ENABLED`（`auth.revocation.enabled`） | `false` | 開啟 feed。關閉 = 不輪詢。 |
| `MORPHYARD_REVOCATION_CLIENT_ID` | — | 在 MCP Gate 註冊的 resource-server client（見下方）。 |
| `MORPHYARD_REVOCATION_CLIENT_SECRET` | — | 它的 secret。在 YAML 中**必須**維持 `${ENV_VAR}` 參照；寫成字面值會拒絕啟動。 |
| `MORPHYARD_REVOCATION_POLL_INTERVAL`（`poll_interval_sec`） | `30` | 輪詢間隔秒數（5–3600）。 |
| `MORPHYARD_REVOCATION_FAIL_MODE`（`fail_mode`） | `open` | MCP Gate 連不上時：`open` 繼續接受 token 並大聲記錄；`closed` 在連續 `stale_after_intervals` × `poll_interval_sec`（YAML，預設 4）沒有成功輪詢後拒絕所有 token，啟動後第一次輪詢成功前也一樣。 |

第一次輪詢抓完整清單；之後只問上次以來的撤銷（重疊 30 秒），每小時再完整抓一次。token 本來就會過期之後，項目即被移除。啟動時會記錄 feed 是否啟用，`GET /health` 的 `revocation` 會顯示 `last_success`、`revoked_count`、`consecutive_failures`、`last_error`、`stale`；feed 過期時 `status` 會變成 `degraded`。

**設定步驟**（每個部署做一次）：

1. **在 MCP Gate 註冊 confidential client。** 主控台 → *OAuth Clients* → *Register trusted client*。名稱例如 `Morphyard revocation feed`；*Redirect URIs* 留空；*Grant types* 只選 `client_credentials`；*Token endpoint authentication*：**Client secret (POST body)**（HTTP Basic 也可以，MCP Gate 兩者都接受）；*Resource server for*：**Morphyard**。註冊後複製 `client_id`（`mcpc_…`）與 client secret——secret 只顯示一次。
2. **綁定到 Morphyard**——若步驟 1 已選 *Resource server for* 就已完成。否則在該 client 那一列點伺服器圖示（*Resource server…*），選 Morphyard 服務後 *Save*；或以主控台管理員呼叫 `PUT /api/oauth/clients/<client_id>/resource-server`，body 為 `{"service_id": "<Morphyard service id>"}`。該列會顯示 *Resource server for Morphyard*。feed 只列出 audience 等於該服務 audience 的 token，所以它必須等於 `<MORPHYARD_BASE_URL>/mcp`。
3. **把憑證交給 Morphyard**（環境變數或 `.env`），然後重啟：
   ```bash
   MORPHYARD_REVOCATION_ENABLED=true
   MORPHYARD_REVOCATION_CLIENT_ID=mcpc_...
   MORPHYARD_REVOCATION_CLIENT_SECRET=...
   ```
4. **確認。** 啟動 log 會出現 `MCP Gate revocation feed: ENABLED …`；`curl -s localhost:5055/health` 會看到最近的 `revocation.last_success`。在 MCP Gate 撤銷一個測試 token，`poll_interval_sec` 內用它呼叫 `/mcp` 會得到 401。`last_error` 出現 `HTTP 401: invalid_client` 表示憑證錯誤；`HTTP 403: unauthorized_client` 表示 client 尚未綁定伺服器。

## Tool 核准、存取規則與配額

預設關閉。開啟後，Morphyard 會在自己的 tool 上執行 MCP Gate 提供的 server 端 middleware（核准與規則需要 MCP Gate 1.6，配額與呼叫回報需要 1.7；`src/auth/mcp_gate_hooks.py` 是 MCP Gate `examples/mcp_gate_hooks.py` 未經修改的副本）：

- **核准。** 只有管理員在 MCP Gate 管理台核准的 tool 定義，才會出現在 `tools/list`、才能被 `tools/call` 執行。每份定義以 SHA-256 雜湊釘住，所以說明一改就算是新的定義。MCP Gate 還不認得的定義會立刻隱藏並回報給它，在管理台等待核准。被拒絕的呼叫和不存在的 tool 得到相同的回覆：`Tool '<name>' is not available on this server.`
- **存取規則。** 在 MCP Gate 為 Morphyard 設定的*存取控制*規則，會套用到每個 token（它的 `jti`、`client_id`、`sub` 與 `scope`）。呼叫者被拒絕、或不在其「限定這些 tool」規則內的 tool 會隱藏，呼叫時和不存在的 tool 一樣被拒絕。token 缺少所需 scope 的 tool 仍會列出，呼叫時收到 **HTTP 403** `WWW-Authenticate: Bearer error="insufficient_scope", scope="<scope>"`。支援追加授權的 client 會請使用者同意這個 scope 再重試，其他 client 則會顯示寫明 scope 的原因說明。管理台的變更在一次輪詢內就會套用到 Morphyard。
- **配額。** 套用 MCP Gate「存取」分頁設定的每分鐘與每日上限。超過上限的呼叫會被拒絕，錯誤訊息會說明多久後可以再試：`Quota reached for tool 'pdf_rotate': 100 calls per day. Try again in 5 h 12 min.`
- **呼叫回報。** 每次 tool 呼叫都會在背景回報給 MCP Gate 的「工具呼叫」頁：tool 名稱、token 編號、結果、原因代碼、開始時間與耗時。不會送出參數、檔名、回傳內容或錯誤訊息。MCP Gate 依這些回報計算每日用量。
- **Pipeline。** `pipeline` 的每個步驟都會像直接呼叫該 tool 一樣檢查、計數與回報，所以無法透過 `pipeline` 繞過規則或配額。被拒絕的步驟以 tool 錯誤回覆 `Step k of n (<tool>): …`，不會回 403。只要有一個步驟的配額不夠，整個 pipeline 都不會執行，也不會計入任何步驟。

計數的範圍與限制：

- `pipeline` 這次呼叫本身也會計數，所以兩個步驟的 pipeline 會用掉「所有 tool」配額的三次。
- 一個步驟不論處理幾個檔案都只算一次；直接呼叫只收一個檔案的 tool 時，每個檔案算一次。
- 前面的步驟失敗時，後面沒執行的步驟不會回報，每日用量在下次輪詢時退回；每分鐘的用量則要等那一分鐘過去。
- 轉換較久、先回覆 `job_id` 的呼叫，在交出 `job_id` 時就回報為 `ok`；工作之後失敗不會另外回報。Pipeline 的步驟則在結束時回報。
- `job_status`、`job_list` 等輔助 tool 和其他 tool 一樣計數，「所有 tool」的配額也包含它們。
- 每分鐘的用量只存在記憶體，重新啟動後從零開始。尚未送出的回報會在關閉時送出；當時連不到 MCP Gate 就會遺失。

| 變數 / 設定 | 預設 | 說明 |
|---|---|---|
| `MORPHYARD_TOOL_POLICY_ENABLED`（`auth.tool_policy.enabled`） | `false` | 開啟此功能。關閉時不輪詢、不回報、不寫快取，也不套用配額，每個有效的 token 都看得到所有 tool，和以前一樣。需要開啟認證；`AUTH_ENABLED=false` 時開啟會拒絕啟動。 |
| `MORPHYARD_REVOCATION_CLIENT_ID` / `_SECRET` | — | policy feed 和撤銷清單使用同一個 resource server client（見 [Token 撤銷](#token-撤銷) 步驟 1–2），不論撤銷清單本身有沒有開啟。沒設定會拒絕啟動；secret 必須維持 `${ENV_VAR}` 參照。 |
| `MORPHYARD_TOOL_POLICY_POLL_INTERVAL`（`poll_interval_sec`） | `15` | 輪詢 `POST <MCP Gate>/oauth/policy` 的間隔秒數（5–3600）。 |
| `MORPHYARD_TOOL_POLICY_FAIL_MODE`（`fail_mode`） | `closed` | 還沒收到任何 policy 時（從未連上 MCP Gate、也沒有快取）：`closed` 隱藏所有 tool，這是 MCP Gate 建議的做法；`open` 在收到第一份 policy 之前列出並執行所有 tool，這段期間不套用任何規則。 |

最後收到的 policy 會快取在 `<MORPHYARD_DATA_DIR>/mcp_gate_policy.json`（權限 600，以原子方式寫入）。連不到 MCP Gate 時會繼續套用這份 policy，重啟後也一樣。請像保護資料目錄一樣保護這個檔案：能寫入它的人，在下一次成功輪詢之前都能放寬 policy。Morphyard 仍然要用 MCP Gate 的 JWKS 驗證 token，而 JWKS 是第一次使用時才抓取，所以在 MCP Gate 停機時重啟，要等 MCP Gate 恢復回應後才能驗證 token。

啟動 log 會寫 `MCP Gate tool approvals, access rules, quotas and call reports: ENABLED …` 或 `off`。`GET /health` 的 `tool_policy` 會回報 `state`：`feed`（來自 MCP Gate）、`cache`（來自快取檔，MCP Gate 尚未回應）、`open`，或 `closed`（所有 tool 隱藏，此時 `status` 變成 `degraded`），以及 policy 裡已核准的定義、規則、有 scope 的 tool 與配額各有幾個。

**設定步驟：**

1. 依照[撤銷清單](#token-撤銷)的步驟 1–2 設定 resource server client，並設定 `MORPHYARD_REVOCATION_CLIENT_ID` / `_SECRET`。
2. 設定 `MORPHYARD_TOOL_POLICY_ENABLED=true` 後重新啟動。第一次呼叫時 Morphyard 會回報它的 tool；新服務的 tool 會在 MCP Gate 中顯示為待核准（*Services → Morphyard → Tools*），核准前都會隱藏。*Approve all* 可以一次核准服務的第一份清單。
3. **確認。** MCP Gate 的 Morphyard 頁面會顯示 *Tool approvals: enforced* 與**存取規則已執行**，你呼叫一次 tool 後約 10 秒內會出現在「工具呼叫」頁；`curl -s localhost:5055/health` 會看到 `tool_policy.state: feed`。

要更新 hooks 檔的副本：把 MCP Gate 的 `examples/mcp_gate_hooks.py` 複製到 `src/auth/mcp_gate_hooks.py`，把它的 `tests/fixtures/tool_hash_vectors.json` 與 `tool_policy_vectors.json` 複製到 `tests/fixtures/mcp_gate/`，更新 `src/auth/tool_policy.py` 的 `HOOKS_SOURCE`，然後跑測試：測試會確認副本能算出每一筆標準向量。

## 網頁應用程式

用瀏覽器開啟 Morphyard 的網址：拖入檔案、選工具，再下載結果，或直接交給下一個工具處理。每個工具有自己的網址，例如 `/tools/convert`。頁面有英文與繁體中文，第一次開啟時依瀏覽器的語言顯示。每個處理檔案的 MCP 工具都有頁面，共 18 個。在檔案刪除或重新載入頁面之前，都可以回到先前任一步的結果。

網頁應用程式預設開啟，設定 `MORPHYARD_WEB_ENABLED=false` 會關閉頁面和它的 API（`/api/web`）。顯示版本與 AI client 說明的服務介紹頁在 `/about`；關閉網頁應用程式時，`/` 也是這一頁。

- **開啟認證時**，使用者用 MCP Gate 登入（見下方）。同一個人在網頁和 `/mcp` 看到的檔案和工作是同一份。
- **關閉認證時**，連得到伺服器的人都能使用，和 `/mcp` 一樣。每個瀏覽器會得到一個隨機 id，存在 HttpOnly cookie 裡，只看得到自己的檔案和工作。
- **開啟 tool policy 時**，從網頁執行工具和用 MCP 呼叫同一個工具一樣，要通過核准、存取規則、scope 和配額檢查，也會回報給 MCP Gate。上傳和下載檔案不算呼叫工具，不計入配額，也不回報。
- 檔案大小、暫存空間和工作數量沿用上面的限制。網頁只接受上傳的檔案，不接受網址。

### 登入

登入方式有兩種，網頁會依照你開啟的網址，只提供能用的方式。

| 方式 | 什麼時候提供 |
|---|---|
| MCP Gate 的登入頁 | 對外網址（`MORPHYARD_PUBLIC_URL`，留空則用 `MORPHYARD_BASE_URL`）是 `https`，或是 `localhost` 而且在同一台電腦上開啟。MCP Gate 不會把人送回其他網址。 |
| 貼上 token | 一律提供。請使用在 MCP Gate 為這台伺服器簽發的個人存取 token。 |

- **MCP Gate 不需要另外設定。** 第一次登入時，Morphyard 會自動在 MCP Gate 註冊為「Morphyard web app」，並把 client 資料存在 `<資料夾>/web_client.json`（權限 600）。如果 MCP Gate 設定了 `OAUTH_DCR_AUTO_APPROVE=false`，管理員要在主控台核准這個 client 一次。
- **前面有 https 反向代理時**，把 `MORPHYARD_PUBLIC_URL` 設為使用者開啟的網址。
- **一次登入最長 12 小時**，貼上的 token 則到它過期為止。Morphyard 重新啟動後，所有人都要重新登入。瀏覽器只會拿到 HttpOnly cookie 裡的 session id，不會拿到 token。
- **登出**時，也會在 MCP Gate 撤銷這次登入。貼上的 token 不會被撤銷。
- **在 MCP Gate 撤銷某人的 token** 時，如果開啟了[撤銷清單](#token-撤銷)，對方的登入會跟著失效。沒開啟的話，會在 access token 到期、需要續期時失效（MCP Gate 預設 15 分鐘）。

設定 `MORPHYARD_WEB_SIGN_IN=off` 後，連得到伺服器的人都能使用網頁，`/mcp` 則照樣要求 token。只適合用在你信任的網路，可以用哪些名稱連線見[誰可以使用](#誰可以使用)。Morphyard 每次啟動都會記錄一則警告。MCP Gate 針對個人設定的規則和配額，對沒登入的人不適用，他們執行工具也不會回報。未核准的工具和需要 scope 的工具，他們仍然不能使用。

這個 API 在任何版本都可能改變，程式請使用 MCP 工具。

## 改名的變數

Morphyard 在 1.2.2 之前叫 AnyDoc，MCP Gate 以前叫 MCP Center。舊的變數名稱不再讀取，升級時請在環境變數或 `.env` 中改名：

| 1.2.2 之前 | 現在 |
|---|---|
| `MCP_CENTER_URL` | `MCP_GATE_URL` |
| `ANYDOC_BASE_URL` | `MORPHYARD_BASE_URL` |
| `ANYDOC_REVOCATION_ENABLED` | `MORPHYARD_REVOCATION_ENABLED` |
| `ANYDOC_REVOCATION_CLIENT_ID` | `MORPHYARD_REVOCATION_CLIENT_ID` |
| `ANYDOC_REVOCATION_CLIENT_SECRET` | `MORPHYARD_REVOCATION_CLIENT_SECRET` |
| `ANYDOC_REVOCATION_POLL_INTERVAL` | `MORPHYARD_REVOCATION_POLL_INTERVAL` |
| `ANYDOC_REVOCATION_FAIL_MODE` | `MORPHYARD_REVOCATION_FAIL_MODE` |
