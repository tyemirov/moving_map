"""Load the small map that the browser test reads and write its county tile archive."""

import datetime as dt
import gzip
import json
import subprocess
import sys
from pathlib import Path

from geoalchemy2.functions import TableRowElement
from sqlalchemy import create_engine, func, insert, select
from sqlalchemy.orm import Session

from map_database.connection import read_connection_settings
from map_database.geometry import WEB_MERCATOR, StoredGeometry
from map_database.loading import publish_weather_days
from map_database.models import TemperatureObservation, UsCounty, UsCountyCentroid, WeatherStationArea
from tile_archive import Tile, write_archive

COMPOSE = ["bash", str(Path(__file__).resolve().parents[2] / "images/compose.sh")]
STATION = "US000000001"
COUNTY = "SRID=4326;MULTIPOLYGON(((-98.6 39.43,-98.6 39.57,-98.4 39.57,-98.4 39.43,-98.6 39.43)))"
# The county is in this tile.
ZOOM, COLUMN, ROW = 4, 3, 6
# Four of these days match the map's temperature range in two years, so the weather value is 2.
OBSERVATIONS = (
    (dt.date(2023, 1, 1), 15, 2), (dt.date(2023, 1, 2), 16, 10), (dt.date(2023, 1, 3), 25, 20),
    (dt.date(2024, 1, 1), 27, 1), (dt.date(2024, 1, 2), 320, 10),
)


def load_layers(session):
    session.execute(insert(UsCounty).values(gid=1, namelsad="Fixture County", aland=1000, awater=0, geom=COUNTY))
    session.execute(insert(UsCountyCentroid).from_select(
        ["gid", "geom", "county_name"],
        select(UsCounty.gid, func.ST_Centroid(UsCounty.geom, type_=StoredGeometry("POINT")), UsCounty.namelsad),
    ))
    session.execute(insert(WeatherStationArea).values(station_id=STATION, geom=COUNTY))
    session.execute(insert(TemperatureObservation), [
        {"station_id": STATION, "observation_date": day, "observation_year": day.year, "tmax": tmax, "tmin": tmin}
        for day, tmax, tmin in OBSERVATIONS
    ])
    publish_weather_days(session)


def county_tile(session):
    shape = func.ST_AsMVTGeom(func.ST_Transform(UsCounty.geom, WEB_MERCATOR), func.ST_TileEnvelope(ZOOM, COLUMN, ROW),
                              type_=StoredGeometry(srid=WEB_MERCATOR))
    features = select(UsCounty.namelsad, shape.label("geom")).subquery("features")
    return bytes(session.scalar(select(func.ST_AsMVT(TableRowElement(features), "us_counties"))))


def write_tile_release(directory, tile):
    write_archive(
        directory / "county.mbtiles",
        # MBTiles numbers rows from the bottom.
        [Tile(zoom_level=ZOOM, tile_column=COLUMN, tile_row=2 ** ZOOM - 1 - ROW, tile_data=gzip.compress(tile, mtime=0))],
        {
            "name": "Fixture counties", "format": "pbf", "bounds": "-98.60,39.43,-98.40,39.57",
            "center": "-98.50,39.50,4", "minzoom": str(ZOOM), "maxzoom": str(ZOOM),
            "json": json.dumps({"vector_layers": [{"id": "us_counties", "fields": {"namelsad": "String"}}]}),
        },
    )
    (directory / "config.json").write_text(json.dumps({
        "options": {"serveAllFonts": True, "paths": {"root": "/data", "fonts": "/fonts"}},
        "data": {"us-counties": {"mbtiles": "county.mbtiles"}},
    }))
    for filename in ("config.json", "county.mbtiles"):
        (directory / filename).chmod(0o644)


def main(directory):
    engine = create_engine(read_connection_settings(subprocess.run, COMPOSE).url)
    with Session(engine) as session, session.begin():
        load_layers(session)
        tile = county_tile(session)
    if not tile:
        raise SystemExit("The county fixture returned an empty tile")
    write_tile_release(directory, tile)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
