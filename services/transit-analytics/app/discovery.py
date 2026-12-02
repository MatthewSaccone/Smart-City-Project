"""Additive S6 discovery models: stop/route names and submitted destinations."""

from typing import Annotated, Literal
import unicodedata

from pydantic import AfterValidator, Field

from app.locations import ATTRIBUTION, Location, SelectedPoint
from app.models import Identifier, Mode, PageQuery, Route, ScheduleResponse, StopDefinition


def name_query(value):
    if any(unicodedata.category(char).startswith("C") for char in value):
        raise ValueError("Names must not contain control characters")
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if not value or not any(char.isalnum() for char in value):
        raise ValueError("Enter a stop name, route name or route number")
    return value


def folded(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class NameQuery(PageQuery):
    query: Annotated[str, Field(min_length=1, max_length=200), AfterValidator(name_query)]
    mode: Mode | None = None


class StopNamesQuery(NameQuery):
    sort_by: Literal["name", "stop_id"] = "name"


class RouteNamesQuery(NameQuery):
    sort_by: Literal["short_name", "route_id"] = "short_name"


class RouteStopsQuery(PageQuery):
    sort_by: Literal["name", "stop_id"] = "name"


class StopMatch(StopDefinition):
    # Names/route selection do not imply a user location or a fabricated distance.
    distance_m: float | None = Field(default=None, ge=0)
    modes: list[Mode]
    route_ids: list[Identifier]
    # Matching route_ids/modes can be filtered; a selected stop's arrival board
    # still needs names for every serving route, including other modes.
    serving_routes: list[Route]


class NearbyStopsResponse(ScheduleResponse[StopMatch]):
    location: Location | SelectedPoint
    radius_m: float
    attribution: str = ATTRIBUTION
