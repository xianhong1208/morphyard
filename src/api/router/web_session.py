"""Signing in to the web app (`/api/web`). How it works: src/api/web/sign_in.py.

    GET    /api/web/session           whether sign-in is needed, the ways offered, who is signed in
    POST   /api/web/session           {"token": ...}: sign in with a pasted token
    DELETE /api/web/session           sign out
    GET    /api/web/sign-in?next=     go to MCP Gate's sign-in page (opened by the browser, not fetched)
    GET    /api/web/sign-in/callback  back from MCP Gate; goes on to `next`, or `/?sign_in_error=<code>`
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from src.api.web.caller import check_web_header
from src.api.web.sign_in import Session, SignIn, safe_next
from src.domain.exceptions import DomainException
from src.log import get_logger

logger = get_logger("auth")

router = APIRouter(prefix="/api/web", tags=["Web app"], include_in_schema=False)

MAX_TOKEN_BODY = 32 * 1024
_PRIVATE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


class PastedToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str


def _sign_in(request: Request) -> SignIn:
    sign_in = request.app.state.web_sign_in
    if sign_in is None:
        raise DomainException("This server needs no sign-in.", "sign_in_off")
    return sign_in


def _view(sign_in: SignIn, request: Request, session: Session | None) -> dict:
    claims = (session.access.claims or {}) if session else {}
    return {
        "sign_in_required": True,
        "ways": (["mcp_gate"] if sign_in.redirect_offered(request) else []) + ["token"],
        "user": {"name": claims.get("name") or claims.get("email") or claims.get("sub")
                 or session.access.client_id} if session else None,
        "ends_at": int(session.ends_at) if session else None,
    }


@router.get("/session")
async def session(request: Request, response: Response):
    response.headers.update(_PRIVATE)
    sign_in = request.app.state.web_sign_in
    if sign_in is None:
        return {"sign_in_required": False, "ways": [], "user": None, "ends_at": None}
    return _view(sign_in, request, await sign_in.current(request))


@router.post("/session")
async def paste(request: Request, response: Response):
    response.headers.update(_PRIVATE)
    sign_in = _sign_in(request)
    check_web_header(request)  # another site must not sign this browser in as someone else
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_TOKEN_BODY:
            raise DomainException("That is not an access token.", "invalid_token")
    try:
        token = PastedToken.model_validate_json(bytes(body)).token.strip()
    except ValidationError:  # its text would quote the token
        raise DomainException('The request must be {"token": ...}.', "invalid_request") from None
    return _view(sign_in, request, await sign_in.paste(request, response, token))


@router.delete("/session")
async def sign_out(request: Request, response: Response):
    response.headers.update(_PRIVATE)
    sign_in = _sign_in(request)
    check_web_header(request)
    await sign_in.end(request, response)
    return _view(sign_in, request, None)


def _go(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303, headers=_PRIVATE)


def _failed(code: str) -> str:
    return "/?" + urlencode({"sign_in_error": code})


@router.get("/sign-in")
async def begin(request: Request, next: str = "/", moved: bool = False):
    sign_in = _sign_in(request)
    if not sign_in.redirect_offered(request):
        return _go(_failed("mcp_gate_sign_in_unavailable"))
    path = safe_next(next)
    if sign_in.wrong_host(request) and not moved:  # once: a proxy may send a Host of its own every time
        return _go(f"{sign_in.public_url}/api/web/sign-in?moved=1&next={quote(path, safe='')}")
    response = _go("/")
    try:
        response.headers["location"] = await sign_in.begin(request, response, path)
    except DomainException as e:
        return _go(_failed(e.error_code))
    return response


@router.get("/sign-in/callback")
async def callback(request: Request, state: str = "", code: str = "", error: str = ""):
    sign_in = _sign_in(request)
    response = _go("/")
    attempt = sign_in.take_attempt(request, response, state)
    problem = None
    if attempt is None:
        problem = "sign_in_expired"
    elif error or not code:
        logger.info(f"[web sign-in] MCP Gate returned an error: {error[:40]!r}")
        problem = "sign_in_denied" if error == "access_denied" else "sign_in_failed"
    else:
        try:
            await sign_in.finish(request, response, attempt, code)
            response.headers["location"] = attempt.next_path
        except DomainException as e:
            problem = "sign_in_failed" if e.error_code in ("sign_in_required", "invalid_token") else e.error_code
    if problem:
        response.headers["location"] = _failed(problem)
    return response
