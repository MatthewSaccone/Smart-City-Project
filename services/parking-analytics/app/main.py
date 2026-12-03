"""Assemble parking routes, data ingestion, authorization, geocoding and registry lifecycle."""

from shared.auth import configure_openapi, protect_service
import logging
import os
import asyncio

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from shared.registry_client import RegistryClient
from app.routes import router
from app.auth import configure_auth
from app.errors import install_errors
from app.models import HealthResponse, ReadinessResponse
from app.service import ParkingService
from app.ingestion import ParkingIngestion
from app.locations import LocationSearch
from app.location_routes import router as location_router


logging.basicConfig(level=logging.INFO)

SERVICE_ID = "parking-analytics"

SERVICE_ENDPOINT = os.getenv(
    "REGISTRY_ADVERTISED_ENDPOINT",
    "http://localhost:8080",
)

REGISTRY_URL = os.getenv("REGISTRY_URL")
REGISTRY_API_KEY = os.getenv("REGISTRY_API_KEY")


# Create service-local resources once and close them when the process stops.
@asynccontextmanager
async def lifespan(app: FastAPI):
    registry_client = None
    ingestion = None
    locations = None
    configure_auth(app)
    try:
        if REGISTRY_URL and not REGISTRY_API_KEY:
            raise RuntimeError("REGISTRY_API_KEY must be configured when REGISTRY_URL is provided")
        locations = LocationSearch()
        app.state.locations = locations
        app.state.parking = ParkingService(cache_path=os.getenv("PARKING_CACHE_PATH"))
        ingestion = ParkingIngestion(app.state.parking)
        app.state.ingestion = ingestion
        app.state.database = ingestion.database
        await asyncio.to_thread(ingestion.refresh_once)
        if REGISTRY_URL:
            registry_client = RegistryClient(service_id=SERVICE_ID, endpoint=SERVICE_ENDPOINT,
                registry_url=REGISTRY_URL, api_key=REGISTRY_API_KEY, heartbeat_interval=5.0,
                metadata={"environment": os.getenv("APP_ENV", "development")})
            await registry_client.start()
        app.state.registry_client = registry_client
        ingestion.start()
        yield

    finally:
        try:
            if locations is not None:
                await locations.close()
        finally:
            try:
                if ingestion is not None:
                    await asyncio.to_thread(ingestion.close)
            finally:
                if registry_client is not None:
                    await registry_client.stop()


app = FastAPI(dependencies=[protect_service("s4")],
    title="Parking Analytics",
    version="1.1.0",
    lifespan=lifespan,
)

app.include_router(router)
app.include_router(location_router)
install_errors(app)


@app.get("/health", response_model=HealthResponse, operation_id="getHealth")
def health():
    return HealthResponse()


@app.get("/ready", response_model=ReadinessResponse, operation_id="getReadiness")
def ready():
    # Online search does not depend on a local parking catalogue.
    from shared.global_city_provider import configured
    if configured():
        return ReadinessResponse()
    if os.getenv("CITY_PARKING_FILE"):
        from pathlib import Path
        if not Path(os.environ["CITY_PARKING_FILE"]).is_file():
            raise HTTPException(503, "Real parking catalogue not imported")
    else:
        app.state.parking.require_catalog()
    return ReadinessResponse()


@app.get("/")
def root():
    return {
        "service": SERVICE_ID,
        "message": "Parking Analytics service is running",
    }


from app.provider_routes import router as provider_router
app.include_router(provider_router)

configure_openapi(app)
