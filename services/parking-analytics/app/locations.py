"""Parking location contracts and adapter for the shared Photon engine."""

import time
from typing import Literal

from pydantic import Field
from shared.geocoding import ATTRIBUTION, PROVIDER_URL, PhotonLocationSearch, normalized_query
from app.models import ContractModel, SearchItem, SearchResponse, Timestamp, utc_now


class Location(ContractModel):
    location_id: str = Field(pattern=r"^loc_[a-f0-9]{24}$")
    label: str = Field(min_length=1, max_length=400)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    match_type: str
    source: str = "photon_openstreetmap"
    resolved_at: Timestamp


class LocationsResponse(ContractModel):
    items: list[Location]
    requires_selection: bool
    cached: bool
    message: str
    attribution: str = ATTRIBUTION


class SelectedPoint(ContractModel):
    """Caller-selected coordinates, without an invented provider lookup time."""
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    label: Literal["Selected point"] = "Selected point"
    source: Literal["user_selected_coordinates"] = "user_selected_coordinates"
    match_type: Literal["coordinates"] = "coordinates"
    location_id: None = None
    resolved_at: None = None


class NearbyItem(SearchItem):
    distance_m: float = Field(ge=0, allow_inf_nan=False)


class NearbyResponse(SearchResponse):
    items: list[NearbyItem]
    location: Location | SelectedPoint
    radius_m: float
    attribution: str = ATTRIBUTION


class LocationSearch(PhotonLocationSearch):
    """Bind the shared lookup engine to the existing parking API models."""

    env_prefix = "PARKING"
    service_name = "Parking"
    user_agent = "SCMS-Parking/1.2 (+https://github.com/MatthewSaccone/Smart-City-Project)"
    selection_message = "Choose the matching location before searching for parking."
    location_model = Location
    response_model = LocationsResponse

    def __init__(self, *, client=None, clock=utc_now, monotonic=time.monotonic):
        super().__init__(client=client, clock=clock, monotonic=monotonic)
