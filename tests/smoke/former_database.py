"""Build a database in the shape that existed before tracked migrations."""

import datetime as dt

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Index, insert, select
from sqlalchemy.schema import CreateView

from map_database.database import MIGRATIONS
from map_database.geometry import StoredGeometry
from map_database.models import CENTROIDS
from sources import LAYERS

AREA = "SRID=4326;MULTIPOLYGON(((-99 39,-98 39,-98 40,-99 40,-99 39)))"
STATION = "US000000001"
FORMER_SOURCES = {
    "2025.csv.gz": {"url": "https://example.test/2025.csv.gz", "bytes": 7, "sha256": "0" * 64,
                    "source_modified_utc": "2026-01-02T00:00:00+00:00"},
    "ghcnd-stations.txt": {"url": "https://example.test/ghcnd-stations.txt", "bytes": 5, "sha256": "1" * 64,
                           "source_modified_utc": "2026-01-02T00:00:00+00:00"},
    "tl_2026_us_county.zip": {"url": "https://example.test/tl_2026_us_county.zip", "bytes": 9, "sha256": "2" * 64,
                              "source_modified_utc": "2026-01-02T00:00:00+00:00"},
}
OBSERVATIONS = (
    (dt.date(2025, 2, 28), 200, 20), (dt.date(2025, 3, 1), 210, 30), (dt.date(2025, 3, 2), 290, -90),
    (dt.date(2026, 1, 1), 100, 10), (dt.date(2026, 1, 2), 310, 10), (dt.date(2026, 1, 3), 100, -100),
)


def baseline_tables():
    configuration = Config()
    configuration.set_main_option("script_location", str(MIGRATIONS))
    return ScriptDirectory.from_config(configuration).get_revision("baseline").module.BASELINE


def create_former_database(database):
    baseline = baseline_tables()
    tables = baseline.tables
    observations = tables["temperature_observations_by_year"]
    with database.session() as session, session.begin():
        connection = session.connection()
        baseline.create_all(connection)
        for _, model, _, values in LAYERS:
            table = tables[model.__table__.name]
            shape = AREA if table.name != "us_coastline" else "SRID=4326;MULTILINESTRING((-99 39,-98 40))"
            session.execute(insert(table).values(gid=1, geom=shape, **values))
        for centroid, boundary, label in CENTROIDS:
            source = tables[boundary.__table__.name]
            point = source.c.geom.ST_Centroid(type_=StoredGeometry("POINT")).label("geom")
            name = centroid.__table__.columns.keys()[-1]
            view = CreateView(
                select(source.c.gid, point, source.c[label].label(name)), centroid.__table__.name, materialized=True,
            )
            session.execute(view)
            Index(f"{centroid.__table__.name}_geom_idx", view.table.c.geom, postgresql_using="gist").create(connection)
        session.execute(insert(tables["weather_stations"]).values(
            station_id=STATION, latitude=39.5, longitude=-98.5, geom="SRID=4326;POINT(-98.5 39.5)",
        ))
        session.execute(insert(tables["temperature_weather_stations_areas"]), [
            {"station_id": STATION, "geom": AREA}, {"station_id": "US000000002", "geom": AREA},
        ])
        session.execute(insert(observations), [
            {"station_id": STATION, "observation_date": day, "observation_year": day.year, "tmax": tmax, "tmin": tmin}
            for day, tmax, tmin in OBSERVATIONS
        ])
        Index("temperature_observations_by_year_tile_idx", observations.c.station_id, observations.c.observation_year,
              postgresql_include=["tmin", "tmax"], _table=observations)
        session.execute(insert(tables["map_refresh_status"]).values(
            refreshed_at=dt.datetime(2026, 1, 3, tzinfo=dt.UTC), tiger_year=2026, temperature_rows=len(OBSERVATIONS),
            observation_start=OBSERVATIONS[0][0], observation_end=OBSERVATIONS[-1][0], counties=1, weather_areas=2,
            sources=FORMER_SOURCES,
        ))
        session.execute(insert(tables["us_zip_codes_data"]).values(delivery_zipcode="00001", area_name="Area"))
        session.execute(insert(tables["sales_taxes"]).values(state="KS", zipcode="00001", geom=AREA))
