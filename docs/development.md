# Development

[繁體中文](development.zh-TW.md) · [README](../README.md)

## Set up

```bash
git clone https://github.com/xianhong1208/morphyard.git
cd morphyard
uv sync                      # includes the dev group: pytest, ruff
```

The conversion engines are system packages; see [Without Docker](../README.md#without-docker). Without them the unit tests still pass (engines are mocked), but `sweep_routes.py` skips the routes of every missing engine.

### The web app

The pages are in `frontend/` (Node 24 or later). `npm run dev` serves them with live reload and sends `/api` to the Morphyard at `MORPHYARD_BACKEND` (default `http://127.0.0.1:5055`):

```bash
cd frontend
npm ci
npm run dev
npm run lint && npm test && npm run build
```

`static/web` is the committed build and is what the server serves: commit it with every change in `frontend/`.

## Testing

```bash
uv run pytest                              # logic, < 1 s, engines are mocked
uv run ruff check .                        # lint
uv run python scripts/sweep_routes.py      # every advertised path against real engines, ~70 s
uv run python scripts/mcp_smoke.py         # protocol check with a real MCP client (server on :5056)
```

The protocol check needs a server without authentication on port 5056. Start it in another terminal first:

```bash
AUTH_ENABLED=false SERVER_PORT=5056 MORPHYARD_BASE_URL=http://127.0.0.1:5056 MORPHYARD_REVOCATION_ENABLED=false uv run python main.py
```

The three layers answer different questions — is the logic right, do the engines actually produce valid files, can a client really use the tools — and each has caught bugs the others cannot. [docs/architecture.md](architecture.md#testing) says which.

CI (`.github/workflows/ci.yml`) runs all three on every push and pull request to `dev` and `main`: ruff and pytest on the runner, the web app's lint, tests and build, then it builds the Docker image and runs `sweep_routes.py --strict` (a skipped route fails too) and `mcp_smoke.py` inside the container as the server's user, so the engines and fonts checked are the ones that ship. It also checks that a data volume left by a root server still works, and runs the README's quick start command and converts a file through its web app (`scripts/web_smoke.sh`). Run the image checks yourself with `docker build -t morphyard:ci . && bash scripts/docker_smoke.sh morphyard:ci`.

Pushing a release tag `vX.Y.Z` runs `.github/workflows/publish-image.yml`: it builds and tests the image on amd64 and arm64, then pushes it to Docker Hub as `X.Y.Z`, `X.Y` and `latest`. It needs the repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`; without them it only builds and tests.

## Contributing

Bug reports and pull requests are welcome. Branch off `dev` and open the pull request into `dev`; `main` only moves at release time, and both branches accept changes through pull requests only. Keep comments and docstrings in English, run `uv run ruff check .` and `uv run pytest` before opening a PR, and run `scripts/sweep_routes.py` after touching the registry or upgrading an engine. A change in behaviour comes with tests, an entry under `[Unreleased]` in [CHANGELOG.md](../CHANGELOG.md), and updates to both READMEs.
