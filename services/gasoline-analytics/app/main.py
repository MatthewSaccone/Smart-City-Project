"""Initialize the station catalogue, token verifier, durable store and registry lifecycle; install API error handlers."""

from shared.auth import configure_openapi, protect_service, JWTSettings, TokenVerifier
import logging
from pathlib import Path
import os
import re
from uuid import uuid4
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from .storage import Store
from .routes import router

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from shared.registry_client import RegistryClient


logging.basicConfig(level=logging.INFO)

SERVICE_ID = "gasoline-analytics"

SERVICE_ENDPOINT = os.getenv(
    "REGISTRY_ADVERTISED_ENDPOINT",
    "http://localhost:8080",
)

REGISTRY_URL = os.getenv("REGISTRY_URL")
REGISTRY_API_KEY = os.getenv("REGISTRY_API_KEY")


# A catalogue import initializes station data, but readiness must still reflect storage and identity availability.
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.token_verifier = TokenVerifier(JWTSettings.from_env())
    app.state.store = Store(os.getenv("S7_DATABASE_PATH", "data/gasoline.sqlite"))
    catalogue = os.getenv("S7_CATALOG_FILE") or None
    if catalogue and not Path(catalogue).is_file():
        logging.warning("Station catalogue has not been imported yet; service will remain unavailable without an existing catalogue")
        catalogue = None
    app.state.store.initialize(catalogue)
    registry_client = None

    if REGISTRY_URL:
        if not REGISTRY_API_KEY:
            raise RuntimeError(
                "REGISTRY_API_KEY must be configured "
                "when REGISTRY_URL is provided"
            )

        registry_client = RegistryClient(
            service_id=SERVICE_ID,
            endpoint=SERVICE_ENDPOINT,
            registry_url=REGISTRY_URL,
            api_key=REGISTRY_API_KEY,
            heartbeat_interval=5.0,
            metadata={
                "environment": os.getenv(
                    "APP_ENV",
                    "development",
                ),
            },
        )

        await registry_client.start()

    app.state.registry_client = registry_client

    try:
        yield

    finally:
        if registry_client is not None:
            await registry_client.stop()


app = FastAPI(dependencies=[protect_service("s7")],
    title="Gasoline Price Analytics",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {
        "service": SERVICE_ID,
        "status": "healthy",
    }


@app.get("/")
def root():
    return {
        "service": SERVICE_ID,
        "message": "Gasoline Price Analytics is running",
    }


@app.get("/ready")
def ready():
    from shared.global_city_provider import configured
    if not configured() and not app.state.store.ready():
        raise HTTPException(503, "Persistent station catalogue unavailable")
    if not app.state.token_verifier.check_available():
        raise HTTPException(503, "Trusted identity verification is unavailable")
    return {"service": SERVICE_ID, "status": "ready"}


@app.get("/auth/check", tags=["Operations"])
def auth_check():
    """Protected authentication diagnostic."""
    return {"service": SERVICE_ID, "authenticated": True}


app.include_router(router)

@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    raw = request.headers.get("X-Request-ID", "")
    request.state.request_id = raw if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", raw) else "req-" + uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response

def error(request, status, code, message, details=None, headers=None):
    return JSONResponse(status_code=status, content={"error": {
        "code": code, "message": message, "request_id": request.state.request_id,
        "details": details or [], "retryable": status in {429,502,503,504}, "source": "service"
    }}, headers=headers)

@app.exception_handler(HTTPException)
async def http_error(request, exc):
    codes = {400:"BAD_REQUEST",401:"AUTHENTICATION_REQUIRED",403:"FORBIDDEN",404:"NOT_FOUND",
             409:"IDEMPOTENCY_KEY_CONFLICT",422:"VALIDATION_FAILED",503:"SERVICE_UNAVAILABLE"}
    return error(request, exc.status_code, codes.get(exc.status_code,"HTTP_ERROR"), str(exc.detail), headers=exc.headers)

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    bad_json = any(e["type"] == "json_invalid" for e in exc.errors())
    return error(request, 400 if bad_json else 422, "BAD_REQUEST" if bad_json else "VALIDATION_FAILED",
                 "Malformed JSON" if bad_json else "Invalid request values",
                 [{"field":".".join(map(str,e["loc"])),"reason":e["msg"]} for e in exc.errors()])

@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    logging.error("S7 unexpected error: %s", type(exc).__name__)
    response = error(request, 500, "INTERNAL_ERROR", "Unexpected service error")
    response.headers["X-Request-ID"] = request.state.request_id
    return response

configure_openapi(app)
