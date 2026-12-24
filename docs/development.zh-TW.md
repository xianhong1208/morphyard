# 開發

[English](development.md) · [README](../README.zh-TW.md)

## 準備環境

```bash
git clone https://github.com/xianhong1208/morphyard.git
cd morphyard
uv sync                      # 包含 dev 群組：pytest、ruff
```

轉換引擎是系統套件，見[不使用 Docker](../README.zh-TW.md#不使用-docker)。沒有引擎時單元測試仍會通過（引擎都是 mock），但 `sweep_routes.py` 會跳過缺少的引擎負責的路線。

### 網頁應用程式

頁面在 `frontend/`（需要 Node 24 以上）。`npm run dev` 會即時更新頁面，並把 `/api` 轉給 `MORPHYARD_BACKEND` 指定的 Morphyard（預設 `http://127.0.0.1:5055`）：

```bash
cd frontend
npm ci
npm run dev
npm run lint && npm test && npm run build
```

伺服器提供的是已提交的建置結果 `static/web`：每次修改 `frontend/` 都要一起提交。

## 測試

```bash
uv run pytest                              # logic, < 1 s, engines are mocked
uv run ruff check .                        # lint
uv run python scripts/sweep_routes.py      # every advertised path against real engines, ~70 s
uv run python scripts/mcp_smoke.py         # protocol check with a real MCP client (server on :5056)
```

協定檢查需要一個在 5056 埠、關閉認證的伺服器。先在另一個終端機啟動：

```bash
AUTH_ENABLED=false SERVER_PORT=5056 MORPHYARD_BASE_URL=http://127.0.0.1:5056 MORPHYARD_REVOCATION_ENABLED=false uv run python main.py
```

三層各自回答不同的問題 —— 邏輯對不對、引擎是否真的產出有效檔案、client 是否真的能使用這些工具 —— 而每一層都抓到過其他層抓不到的 bug，詳見 [docs/architecture.md](architecture.md#testing)。

CI（`.github/workflows/ci.yml`）在每次 push 與對 `dev`、`main` 的 pull request 時跑這三層：先在 runner 上跑 ruff 與 pytest，以及網頁應用程式的 lint、測試與建置，再 build Docker image，並在容器內以伺服器的使用者跑 `sweep_routes.py --strict`（被跳過的路線也算失敗）與 `mcp_smoke.py`，所以檢查到的引擎與字型就是實際出貨的那一套，也會確認 root 伺服器留下的資料 volume 仍可使用。還會執行 README 快速開始的指令，並透過它的網頁轉一個檔案（`scripts/web_smoke.sh`）。要自己執行 image 檢查：`docker build -t morphyard:ci . && bash scripts/docker_smoke.sh morphyard:ci`。

推送發布 tag `vX.Y.Z` 會執行 `.github/workflows/publish-image.yml`：在 amd64 與 arm64 上建置並測試 image，再以 `X.Y.Z`、`X.Y` 與 `latest` 推到 Docker Hub。需要 repository secrets `DOCKERHUB_USERNAME` 與 `DOCKERHUB_TOKEN`；沒有設定時只建置與測試。

## 貢獻

歡迎回報問題與提交 pull request。從 `dev` 開分支，pull request 也開回 `dev`；`main` 只在發布時前進，兩個分支都只接受 pull request。註解與 docstring 請使用英文，開 PR 前執行 `uv run ruff check .` 與 `uv run pytest`，修改 registry 或升級引擎後請執行 `scripts/sweep_routes.py`。行為上的變更要附測試、在 [CHANGELOG.md](../CHANGELOG.md) 的 `[Unreleased]` 加一筆，並同步更新兩份 README。
