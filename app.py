"""App factory: assemble FastAPI + FastMCP.

This file only wires things together; behaviour lives in the individual modules.
Add features in those modules, not here.
"""
import importlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastmcp import FastMCP
from pydantic import BaseModel

from src.version import get_version
from src.auth import (
    build_auth_provider,
    init_revocation,
    init_tool_policy,
    resolve_auth_settings,
    revocation_lifespan,
)
from src.api.router.files import install_access_log_redaction
from src.api.web.sign_in import init_sign_in
from src.config.config_manager import Config
from src.domain.fetch import init_fetch
from src.domain.files import files_lifespan, init_files, resolve_public_url
from src.domain.jobs import jobs_lifespan, init_jobs
from src.log import get_api_logger
from src.middleware.request_id import RequestIdMiddleware
from src.middleware.request_logging import RequestLogMiddleware

api_logger = get_api_logger()

_INSTRUCTIONS_PATH = Path(__file__).parent / "config" / "instructions.md"


def _load_instructions(path: Path = _INSTRUCTIONS_PATH) -> str:
    """Load the MCP `instructions` text from a Markdown file."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        api_logger.warning(f"Instructions file not found: {path}, using default")
        return "MCP Service"


def _apply_convert_config(config: BaseModel) -> None:
    """Push `config.convert` into the modules that own the corresponding constants.

    max_input_mb, max_hops and engine_timeout_sec used to be hard-coded only, which made
    the `convert:` section of config.yaml silently ineffective - the hardest kind of
    configuration bug to notice. An unset engine_timeout_sec keeps each engine's default.
    """
    convert = getattr(config, "convert", None)
    if convert is None:
        return

    from src.domain.convert import limiter, registry, service
    from src.domain.convert.engines import base

    service.MAX_INPUT_MB = convert.max_input_mb
    registry.MAX_HOPS = convert.max_hops
    base.ENGINE_TIMEOUT_SEC = convert.engine_timeout_sec
    slots = limiter.configure(
        convert.max_concurrent_conversions,
        convert.max_queued_conversions,
        convert.queue_timeout_sec,
    )
    api_logger.info(
        f"Convert config: max_input={convert.max_input_mb}MB, "
        f"max_hops={convert.max_hops}, engine_timeout={f'{convert.engine_timeout_sec}s' if convert.engine_timeout_sec else 'engine defaults'}, "
        f"concurrent={slots.max_concurrent}, queued={slots.max_queued}, "
        f"queue_timeout={slots.queue_timeout_sec:g}s"
    )


async def _sweep_stale_libreoffice_profiles() -> None:
    """Remove LibreOffice profiles that earlier runs left in the temp directory.

    Each conversion deletes its own profile; this catches what a crash, a kill -9 or a
    version before 1.2.2 left behind. Never fatal: a failed sweep only means leftovers.
    """
    import asyncio

    from src.domain.convert.engines.libreoffice import sweep_stale_profiles

    try:
        await asyncio.to_thread(sweep_stale_profiles)
    except Exception as e:  # pragma: no cover - defensive
        api_logger.warning(f"Could not sweep stale LibreOffice profiles: {e}")


def _raise_mcp_body_limit(max_input_mb: int) -> None:
    """Raise the MCP streamable-HTTP request body limit.

    The MCP SDK transport accepts only 4 MiB by default (`DEFAULT_MAX_REQUEST_BODY_SIZE`)
    and answers a bare 413 before parsing anything larger. Base64 inflates files by 4/3, so
    the default effectively caps uploads at ~3 MB - an order of magnitude below the 50 MB
    this service advertises.

    Why a monkey patch: FastMCP's `http_app()` does not expose the parameter, its session
    manager subclass does not forward it, and the manager is only constructed inside the
    lifespan, so there is no instance to configure. Adding a default in the base class
    `__init__` is the least invasive option.

    The transport limit is deliberately set above the service-level check (x1.5 covers the
    base64 overhead plus JSON framing) so that "file too large" is reported by the service
    with a helpful message rather than by the transport as a bare 413 - which an AI client
    cannot interpret and will simply retry.
    """
    limit_bytes = int(max_input_mb * 1.5 * 1024 * 1024)

    from mcp.server import streamable_http_manager as shm

    original = shm.StreamableHTTPSessionManager.__init__
    if getattr(original, "_morphyard_patched", False):
        return

    def patched(self, *args, **kwargs):
        kwargs.setdefault("max_request_body_size", limit_bytes)
        original(self, *args, **kwargs)

    patched._morphyard_patched = True
    shm.StreamableHTTPSessionManager.__init__ = patched
    api_logger.info(
        f"MCP request body limit raised to {limit_bytes / 1024 / 1024:.0f} MiB "
        f"(default is 4 MiB, which caps uploads at ~3MB after base64)"
    )


def create_app(config: BaseModel, transport: str):
    """Build and configure the combined FastAPI + FastMCP application."""
    if not isinstance(config, BaseModel):
        raise RuntimeError("create_app requires a Pydantic ConfigModel instance.")

    # --- App metadata ---
    app_config = getattr(config, 'app', None)
    app_name = getattr(app_config, 'name', 'Morphyard')
    # Always pyproject.toml's version (src/version.py); config's app.version is ignored.
    app_version = get_version()
    app_title = getattr(app_config, 'title', 'Morphyard')
    app_description = getattr(app_config, 'description', '')
    instructions = _load_instructions()

    # --- Conversion settings (must run before the MCP app is built: the body limit
    #     affects transport construction) ---
    _apply_convert_config(config)
    _raise_mcp_body_limit(getattr(getattr(config, 'convert', None), 'max_input_mb', 50))

    # --- MCP instance. FastMCP wraps the /mcp endpoint with its own bearer-token check and
    #     publishes /.well-known/oauth-protected-resource when MCP Gate issues the tokens. ---
    auth = build_auth_provider(config, env_refs=Config.get_env_refs())
    mcp = FastMCP(name=app_name, version=app_version, instructions=instructions, auth=auth)

    # --- MCP Gate tool approvals + access rules (off by default): a FastMCP middleware on the
    #     server and the step-up gate (ASGI) in front of its HTTP handler ---
    tool_policy = init_tool_policy(config, env_refs=Config.get_env_refs())
    http_middleware = tool_policy.install(mcp) if tool_policy is not None else None
    mcp_app = mcp.http_app(transport=transport, middleware=http_middleware)

    # --- MCP Gate revocation feed: built here, polled for the app's lifetime (no-op when off) ---
    init_revocation(config, env_refs=Config.get_env_refs())

    # --- Stored files + signed download and upload links (raises on an unusable signing key) ---
    init_files(config, env_refs=Config.get_env_refs())

    # --- Jobs: conversions that outlive their call (in memory) ---
    init_jobs(config)

    # --- URL inputs: allow/deny lists and the fetch time limit ---
    init_fetch(config)

    # --- Web app sign-in with MCP Gate (None: off) ---
    web_sign_in = init_sign_in(config, auth) if config.web.enabled else None

    @asynccontextmanager
    async def lifespan(app):
        await _sweep_stale_libreoffice_profiles()
        install_access_log_redaction()
        async with mcp_app.lifespan(app):
            try:
                async with revocation_lifespan(), files_lifespan(), jobs_lifespan():
                    yield
            finally:
                if web_sign_in is not None:
                    await web_sign_in.aclose()
                if tool_policy is not None:
                    await tool_policy.close()

    # --- FastAPI instance ---
    fastapi_app = FastAPI(
        title=app_title,
        description=app_description,
        version=app_version,
        lifespan=lifespan,
    )
    fastapi_app.state.config = config
    fastapi_app.state.instructions = instructions
    fastapi_app.state.auth_settings = resolve_auth_settings(config)
    fastapi_app.state.web_sign_in = web_sign_in  # None: the web app needs no sign-in

    # --- Load modules ---
    modules_conf = getattr(config, 'modules', None)
    if modules_conf is None:
        raise RuntimeError("Modules configuration is missing.")

    for module_name in (modules_conf.enabled or []):
        module_config = Config.get_module_model(module_name)
        if not module_config:
            api_logger.warning(f"No configuration found for module '{module_name}'")
            continue

        try:
            for attr, label in [
                ('api_router', 'API router'),
                ('mcp_tools', 'MCP tools'),
                ('mcp_prompts', 'MCP prompts'),
                ('mcp_resources', 'MCP resources'),
            ]:
                cfg = getattr(module_config, attr, None)
                if not cfg:
                    continue
                module_path = getattr(cfg, 'module', None)
                func_name = (
                    getattr(cfg, 'router_name', None) if attr == 'api_router'
                    else getattr(cfg, 'function_name', None)
                )
                if not module_path or not func_name:
                    continue
                try:
                    mod = importlib.import_module(module_path)
                    obj = getattr(mod, func_name)
                    if attr == 'api_router':
                        fastapi_app.include_router(obj, prefix=getattr(cfg, 'prefix', None))
                    else:
                        obj(mcp)
                    api_logger.info(f"{label} loaded: {module_name}")
                except Exception as e:
                    api_logger.error(f"Failed to load {label} {module_name}: {e}")
        except Exception as e:
            api_logger.error(f"Error loading module '{module_name}': {e}")

    # --- Health ---
    try:
        from src.api.router.health import router as health_router
        fastapi_app.include_router(health_router)
    except Exception as e:
        api_logger.error(f"Failed to load health router: {e}")

    # --- Signed download links for stored files ---
    from src.api.router.files import router as files_router
    fastapi_app.include_router(files_router)

    # --- Signed single-use upload URLs (made by the create_upload tool) ---
    from src.api.router.uploads import router as uploads_router
    fastapi_app.include_router(uploads_router)

    # --- The web app's API ---
    if config.web.enabled:
        from src.api.router.web import router as web_router
        from src.api.router.web_session import router as web_session_router
        fastapi_app.include_router(web_session_router)
        fastapi_app.include_router(web_router)

        # --- The web app's pages: / and /tools/<tool> (before the index router, which also has /) ---
        from src.api.router.web_pages import install_web_pages
        install_web_pages(fastapi_app)

    # --- OAuth discovery for clients that probe the root / legacy well-known paths ---
    if fastapi_app.state.auth_settings is not None:
        from src.api.router.oauth_discovery import router as discovery_router
        fastapi_app.include_router(discovery_router)

    # --- Index (landing page at /) ---
    try:
        from src.api.router.index import router as index_router
        fastapi_app.include_router(index_router)
    except Exception as e:
        api_logger.error(f"Failed to load index router: {e}")

    # --- Error handlers ---
    try:
        from src.middleware.error_handler import register_error_handlers
        register_error_handlers(fastapi_app)
    except Exception as e:
        api_logger.error(f"Failed to register error handlers: {e}")

    # --- Mount the MCP app last. Mounting (rather than copying its routes) keeps FastMCP's own
    #     middleware stack, which is where bearer tokens are verified and the request context
    #     for tools is set up. Starlette matches routes in order, so the FastAPI routes above
    #     (/, /health, /docs) still win; everything else (/mcp, /.well-known/*) goes to FastMCP. ---
    fastapi_app.mount("/", mcp_app)

    # --- Middleware stack (outermost runs first) ---
    from src.api.router.oauth_discovery import WellKnownCORSMiddleware
    from src.middleware.host_guard import HostGuardMiddleware
    guarded = WellKnownCORSMiddleware(fastapi_app)
    open_part = "/" if auth is None else "/api/web" if web_sign_in is None else None
    if open_part:
        guarded = HostGuardMiddleware(guarded, [config.auth.base_url or "", resolve_public_url(config)], open_part)
    log_wrapped = RequestLogMiddleware(app=guarded)
    return RequestIdMiddleware(app=log_wrapped)
