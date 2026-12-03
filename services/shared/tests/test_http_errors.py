"""Check common correlation, error envelope and privacy rules."""

import json
import logging
from types import SimpleNamespace

import pytest

from shared.http_errors import RedactProviderQueries, correlation_id, error_response


def test_correlation_id_and_error_envelope():
    assert correlation_id("request-123:ok") == "request-123:ok"
    generated = correlation_id("unsafe\nvalue")
    assert len(generated) == 32 and generated.isalnum()
    request = SimpleNamespace(state=SimpleNamespace(request_id=generated))
    result = error_response(request, 503, "Unavailable", headers={"Retry-After": "30"})
    assert result.status_code == 503
    assert result.headers["X-Request-ID"] == generated
    assert result.headers["Retry-After"] == "30"
    assert json.loads(result.body)["error"] == {
        "code": "SERVICE_UNAVAILABLE", "message": "Unavailable", "request_id": generated,
        "details": [], "retryable": True, "source": "service",
    }


@pytest.mark.parametrize("logger,args,index,redacted", [
    ("httpx", ("GET", "https://example.test/?private=value"), 1, True),
    ("uvicorn.access", ("client", "GET", "/v1/parking/locations?query=private"), 2, True),
    ("uvicorn.access", ("client", "GET", "/v1/parking/facilities?page=1"), 2, False),
])
def test_redaction_respects_service_path(logger, args, index, redacted):
    filter_ = RedactProviderQueries()
    filter_.access_path_prefix = "/v1/parking/locations?"
    record = logging.LogRecord(logger, logging.INFO, "test", 1, "%s " * len(args), args, None)
    assert filter_.filter(record)
    expected = args[index].split("?", 1)[0] + "?<query-redacted>" if redacted else args[index]
    assert record.args[index] == expected
