"""Domain-level exceptions

A single exception hierarchy. Middleware converts these into HTTP responses.
To add a new exception:
1. Subclass DomainException
2. If it should not be a 500, map its error_code in _HTTP_STATUS_BY_ERROR_CODE
"""

from typing import Any


class DomainException(Exception):
    """Base class for all domain exceptions"""

    def __init__(self, message: str, error_code: str, details: dict[str, Any] | None = None):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        super().__init__(message)


# error_code -> HTTP status. The conversion errors (UnsupportedFormatError,
# NoConversionPathError, ConversionFailedError in convert/types.py) map to 500.
# server_busy (convert/limiter.py) is 503, sent with a Retry-After header.
_HTTP_STATUS_BY_ERROR_CODE: dict[str, int] = {
    "server_busy": 503,
    # The web app's API (src/api/web/, src/api/router/web.py)
    "sign_in_required": 401,
    "sign_in_off": 404,
    "invalid_token": 401,
    "mcp_gate_unreachable": 503,
    "web_header_required": 403,
    "tool_not_available": 404,
    "tool_needs_scope": 403,
    "quota_exceeded": 429,
    "invalid_request": 400,
    "invalid_options": 422,
    "wrong_file_count": 422,
    "request_too_large": 413,
    "file_not_found": 404,
    "job_not_found": 404,
    "too_many_jobs": 429,
}


def get_http_status_for_exception(exception: DomainException) -> int:
    """Map domain exception to HTTP status code"""
    return _HTTP_STATUS_BY_ERROR_CODE.get(exception.error_code, 500)
