"""Read the fixed-width NOAA station list."""

import logging
import math
import re
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

LOGGER = logging.getLogger("moving_map.stations")

# The position of each required field in a line.
FIELDS = {"station ID": (0, 11), "latitude": (12, 20), "longitude": (21, 30), "elevation": (31, 37), "state": (38, 40)}
DESCRIPTION_START = 41
# NOAA writes this number when it does not know the elevation.
UNKNOWN_ELEVATION = -999.9
# The largest absolute value of each number.
LIMITS = {"latitude": 90.0, "longitude": 180.0, "elevation": math.inf}
DISTANCE = re.compile(r"\d+(\.\d+)?")
DIRECTION = re.compile(r"[NESW]{1,3}")
DESCRIPTION_LIMIT = 100


class Station(TypedDict):
    """One weather station with its position. NOAA does not know every elevation."""

    station_id: str
    latitude: float
    longitude: float
    elevation: float | None
    state: str
    location_description: str | None
    distance: float | None
    direction: str | None


def read_number(fields: dict[str, str], name: str, position: str) -> float:
    """Return a coordinate or an elevation, or stop when the list holds another value."""
    try:
        number = float(fields[name])
    except ValueError:
        number = math.nan
    if not (math.isfinite(number) and abs(number) <= LIMITS[name]):
        raise ValueError(f"Invalid {name} {fields[name]!r} of station {fields['station ID']} on {position}")
    return number


def read_stations(path: Path) -> Iterator[Station]:
    """Yield each station in the United States that has every required field, and report the others."""
    with path.open(encoding="utf-8") as station_list:
        for line_number, line in enumerate(station_list, 1):
            if not line.lower().startswith("us"):
                continue
            position = f"line {line_number} of {path.name}"
            fields = {name: line[start:end].strip() for name, (start, end) in FIELDS.items()}
            missing = [name for name, value in fields.items() if not value]
            if missing:
                LOGGER.warning("Skipped station %s on %s: no %s", fields["station ID"], position, ", ".join(missing))
                continue
            words = line[DESCRIPTION_START:].split()
            distance = direction = None
            if len(words) >= 2 and DISTANCE.fullmatch(words[-2]) and DIRECTION.fullmatch(words[-1]):
                *words, distance, direction = words
            description = " ".join(words).replace(",", "").replace('"', "").strip()
            elevation = read_number(fields, "elevation", position)
            yield {
                "station_id": fields["station ID"], "latitude": read_number(fields, "latitude", position),
                "longitude": read_number(fields, "longitude", position),
                "elevation": None if elevation == UNKNOWN_ELEVATION else elevation, "state": fields["state"],
                "location_description": description[:DESCRIPTION_LIMIT] or None,
                "distance": float(distance) if distance else None, "direction": direction,
            }
