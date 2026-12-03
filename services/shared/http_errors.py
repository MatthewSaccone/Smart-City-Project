"""Shared S4/S6 error envelope and privacy-preserving logging primitives.

Middleware and request validation remain service-specific because their
accepted inputs and error codes differ.
"""

import logging
import re
import uuid

from fastapi.responses import JSONResponse


CODES = {400: "BAD_REQUEST", 401: "AUTHENTICATION_REQUIRED", 403: "FORBIDDEN",
         404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 409: "RESOURCE_CONFLICT", 422: "VALIDATION_FAILED",
         429: "RATE_LIMITED", 500: "INTERNAL_ERROR", 502: "UPSTREAM_FAILURE",
         503: "SERVICE_UNAVAILABLE", 504: "UPSTREAM_TIMEOUT"}


def error_response(request, status, message, details=None, headers=None):
    request_id = request.state.request_id
    return JSONResponse(status_code=status, content={"error": {
        "code": CODES.get(status, "BAD_REQUEST"), "message": message,
        "request_id": request_id, "details": details or [],
        "retryable": status in {429, 502, 503, 504}, "source": "service",
    }}, headers={**(headers or {}), "X-Request-ID": request_id})


def correlation_id(incoming):
    """Accept bounded safe IDs, otherwise create an opaque request ID."""
    return incoming if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", incoming) else uuid.uuid4().hex


class RedactProviderQueries(logging.Filter):
    """Strip sensitive query strings from HTTPX and selected access-log paths."""

    access_path_prefix = ""

    def filter(self, record):
        if isinstance(record.args, tuple):
            args = list(record.args)
            index = 1 if record.name == "httpx" else 2
            if len(args) > index:
                path = str(args[index])
                if "?" in path and (record.name == "httpx" or path.startswith(self.access_path_prefix)):
                    args[index] = path.split("?", 1)[0] + "?<query-redacted>"
                    record.args = tuple(args)
        return True
