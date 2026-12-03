"""S6-local implementation of the platform error and request-correlation contract."""

import logging

from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.models import utc_now
from shared.http_errors import CODES, RedactProviderQueries, correlation_id, error_response

LOG = logging.getLogger("transit")


class RedactQueries(RedactProviderQueries):
    """Keep this service’s submitted location queries out of access logs."""

    access_path_prefix = "/v1/transit/"


def install_errors(app):
    """Install the service-specific middleware and validation responses."""
    logging.getLogger("httpx").addFilter(RedactQueries())
    logging.getLogger("uvicorn.access").addFilter(RedactQueries())
    @app.middleware("http")
    async def correlate(request, call_next):
        incoming = request.headers.get("X-Request-ID", "")
        request.state.request_id = correlation_id(incoming)
        request.state.received_at = utc_now()
        try:
            if (request.url.path.startswith("/v1/transit") and request.method == "GET" and
                    (request.headers.get("content-length", "0") != "0" or "transfer-encoding" in request.headers)):
                response = error_response(request, 400, "GET transit operations do not accept a body")
            elif any(len(request.query_params.getlist(key)) > 1 for key in request.query_params):
                response = error_response(request, 422, "Repeated query parameters are not supported")
            else:
                response = await call_next(request)
        except Exception as exc:
            LOG.error("request_id=%s error_type=%s", request.state.request_id, type(exc).__name__)
            response = error_response(request, 500, "Unexpected transit service error")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return error_response(request, exc.status_code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        details = [{"field": ".".join(map(str, item["loc"])), "reason": item["type"]} for item in exc.errors()]
        return error_response(request, 422, "Request validation failed", details)
