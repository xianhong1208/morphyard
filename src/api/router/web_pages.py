"""The web app's pages: `/`, `/tools/<tool>` and their files under `/assets`.

`static/web` is the committed build of `frontend/`. Every page is the same document; the script in
it shows the page that belongs to the address, and says so when there is none.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.staticfiles import StaticFiles

BUILD = Path(__file__).resolve().parents[3] / "static" / "web"

_PAGE_HEADERS = {
    "Cache-Control": "no-cache",  # an update shows at once; its script and style have new names
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; "
                               "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


class _Assets(StaticFiles):
    """Files whose names hold a hash of their content."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def install_web_pages(app: FastAPI) -> None:
    async def page() -> FileResponse:
        return FileResponse(BUILD / "index.html", headers=_PAGE_HEADERS)

    async def licences() -> FileResponse:
        return FileResponse(BUILD / "licences.txt", headers=_PAGE_HEADERS)

    for path in ("/", "/tools/{tool}"):
        app.add_api_route(path, page, methods=["GET", "HEAD"], include_in_schema=False)
    app.add_api_route("/licences.txt", licences, methods=["GET", "HEAD"], include_in_schema=False)
    app.mount("/assets", _Assets(directory=BUILD / "assets"))
