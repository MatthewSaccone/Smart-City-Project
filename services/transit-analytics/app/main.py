"""Assemble transit routes, data repository, location lookup, auth and registry lifecycle."""

from shared.auth import configure_openapi, protect_service, JWTSettings, TokenVerifier
import logging
import os
import asyncio

from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.registry_client import RegistryClient
from app.errors import install_errors
from app.models import HealthResponse, ReadyResponse
from app.repository import Repository
from app.routes import router
from app.service import TransitService
from app.locations import LocationSearch
from app.discovery_routes import router as discovery_router


logging.basicConfig(level=logging.INFO)

SERVICE_ID = "transit-analytics"

SERVICE_ENDPOINT = os.getenv(
    "REGISTRY_ADVERTISED_ENDPOINT",
    "http://localhost:8080",
)

REGISTRY_URL = os.getenv("REGISTRY_URL")
REGISTRY_API_KEY = os.getenv("REGISTRY_API_KEY")


# Keep the timetable/repository and lookup caches local to this instance; registration depends on readiness.
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.token_verifier = TokenVerifier(JWTSettings.from_env())
    registry_client = None
    repository = None
    locations = None
    try:
        if REGISTRY_URL and not REGISTRY_API_KEY:
            raise RuntimeError("REGISTRY_API_KEY must be configured when REGISTRY_URL is provided")
        locations = LocationSearch()
        app.state.locations = locations
        repository = Repository()
        app.state.repository = repository
        app.state.database = repository.database
        app.state.transit = TransitService(repository)
        await asyncio.to_thread(repository.refresh)
        if REGISTRY_URL:
            registry_client = RegistryClient(service_id=SERVICE_ID, endpoint=SERVICE_ENDPOINT,
                registry_url=REGISTRY_URL, api_key=REGISTRY_API_KEY, heartbeat_interval=5.0,
                metadata={"environment": os.getenv("APP_ENV", "development")})
            await registry_client.start()
        app.state.registry_client = registry_client
        repository.start()
        yield
    finally:
        try:
            if locations is not None:
                await locations.close()
        finally:
            try:
                if repository is not None:
                    await asyncio.to_thread(repository.close)
            finally:
                if registry_client is not None:
                    await registry_client.stop()


app = FastAPI(dependencies=[protect_service("s6")],
    title="Public Transit Analytics",
    version="1.1.0",
    lifespan=lifespan,
)
app.include_router(router)
app.include_router(discovery_router)
install_errors(app)


@app.get("/health", response_model=HealthResponse, operation_id="getHealth")
async def health():
    return HealthResponse()


@app.get("/ready", response_model=ReadyResponse, operation_id="getReadiness")
def ready():
    # A configured external provider does not require a local GTFS import.
    from shared.transitland_provider import configured
    if configured():
        return ReadyResponse()
    if os.getenv("CITY_GTFS_FILE"):
        from shared.published_transit import open_timetable, context, utcnow
        conn, meta = open_timetable()
        try:
            context(conn, meta, utcnow())
        finally:
            conn.close()
    else:
        app.state.transit.context()
    return ReadyResponse()


@app.get("/")
def root():
    return {
        "service": SERVICE_ID,
        "message": "Public Transit Analytics service is running",
    }


from app.provider_routes import router as provider_router
app.include_router(provider_router)

configure_openapi(app)
