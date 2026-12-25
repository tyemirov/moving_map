"""Read the fixed-width NOAA station list."""

import re

DISTANCE = re.compile(r"\d+(\.\d+)?")
DIRECTION = re.compile(r"[NESW]{1,3}")
DESCRIPTION_LIMIT = 100


def read_stations(path):
    """Yield each station in the United States that has a complete location."""
    with open(path, encoding="utf-8") as station_list:
        for line in station_list:
            if not line.lower().startswith("us"):
                continue
            station_id, latitude, longitude, elevation, state = (
                line[start:end].strip() for start, end in ((0, 11), (12, 20), (21, 30), (31, 37), (38, 40))
            )
            if not (station_id and latitude and longitude and elevation and state):
                continue
            words = line[41:].split()
            distance = direction = None
            if len(words) >= 2 and DISTANCE.fullmatch(words[-2]) and DIRECTION.fullmatch(words[-1]):
                *words, distance, direction = words
            description = " ".join(words).replace(",", "").replace('"', "").strip()
            yield {
                "station_id": station_id, "latitude": float(latitude), "longitude": float(longitude),
                "elevation": float(elevation), "state": state,
                "location_description": description[:DESCRIPTION_LIMIT] or None,
                "distance": float(distance) if distance else None, "direction": direction,
            }
