"""Transit location contracts and adapter for the shared Photon engine."""

import time
from typing import Literal

from pydantic import Field
from shared.geocoding import ATTRIBUTION, PROVIDER_URL, PhotonLocationSearch, normalized_query
from app.models import Model, Timestamp, utc_now


class Location(Model):
    location_id: str = Field(pattern=r"^loc_[a-f0-9]{24}$")
    label: str = Field(min_length=1, max_length=400)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    match_type: str
    source: str = "photon_openstreetmap"
    resolved_at: Timestamp


class LocationsResponse(Model):
    items: list[Location]
    requires_selection: bool
    cached: bool
    message: str
    attribution: str = ATTRIBUTION


class SelectedPoint(Model):
    """Caller-selected coordinates, without an invented provider lookup time."""
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    label: Literal["Selected point"] = "Selected point"
    source: Literal["user_selected_coordinates"] = "user_selected_coordinates"
    match_type: Literal["coordinates"] = "coordinates"
    location_id: None = None
    resolved_at: None = None


class LocationSearch(PhotonLocationSearch):
    """Bind the shared lookup engine to the existing transit API models."""

    env_prefix = "TRANSIT"
    service_name = "Transit"
    user_agent = "SCMS-Transit/1.1 (+https://github.com/MatthewSaccone/Smart-City-Project)"
    selection_message = "Choose the matching location before searching for transit stops."
    location_model = Location
    response_model = LocationsResponse

    def __init__(self, *, client=None, clock=utc_now, monotonic=time.monotonic):
        super().__init__(client=client, clock=clock, monotonic=monotonic)
