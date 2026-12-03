"""Parking-local implementation of the adopted common error/request-ID contract."""

import logging

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.models import utc_now
from shared.http_errors import CODES, RedactProviderQueries, correlation_id, error_response


logger = logging.getLogger("parking")


class RedactLocationQueries(RedactProviderQueries):
    """Keep this service’s submitted location queries out of access logs."""

    access_path_prefix = "/v1/parking/locations?"


def install_errors(app):
    """Install the service-specific middleware and validation responses."""
    logging.getLogger("httpx").addFilter(RedactLocationQueries())
    logging.getLogger("uvicorn.access").addFilter(RedactLocationQueries())
    @app.middleware("http")
    async def correlate(request: Request, call_next):
        incoming = request.headers.get("X-Request-ID", "")
        request.state.request_id = correlation_id(incoming)
        request.state.received_at = utc_now()
        try:
            if (request.method == "GET" and request.url.path.startswith("/v1/parking/")
                    and (request.headers.get("content-length", "0") != "0" or "transfer-encoding" in request.headers)):
                response = error_response(request, 400, "GET parking operations do not accept a body")
            else:
                response = await call_next(request)
        except Exception as exc:
            # Do not log exception bodies, credentials or raw observation inputs.
            logger.error("request_id=%s error_type=%s", request.state.request_id, type(exc).__name__)
            response = error_response(request, 500, "Unexpected parking service error")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        return error_response(request, exc.status_code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        malformed = any(error["type"] == "json_invalid" or
                        error["loc"] == ("body",) and error["type"] in {"model_attributes_type", "model_type"}
                        for error in exc.errors())
        # Only field paths and error types: no submitted pseudonyms/coordinates/tokens.
        details = [{"field": ".".join(map(str, error["loc"])), "reason": error["type"]}
                   for error in exc.errors()]
        return error_response(request, 400 if malformed else 422,
                              "Malformed request structure" if malformed else "Request validation failed", details)
