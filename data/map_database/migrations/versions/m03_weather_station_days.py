"""Store the weather layer in a table and calculate it from the existing observations."""

from alembic import op
from sqlalchemy import (
    Column, Integer, MetaData, Numeric, PrimaryKeyConstraint, Table, Text, cast, distinct, func, insert, select,
)

from map_database.geometry import StoredGeometry

revision = "weather_station_days"
down_revision = "centroid_tables"

SCHEMA = MetaData()
AREAS = Table("temperature_weather_stations_areas", SCHEMA,
              Column("station_id", Text), Column("geom", StoredGeometry("MULTIPOLYGON")))
OBSERVATIONS = Table("temperature_observations_by_year", SCHEMA,
                     Column("station_id", Text), Column("observation_year", Integer),
                     Column("tmax", Integer), Column("tmin", Integer))


def upgrade():
    layer = op.create_table(
        "weather_station_days",
        Column("station_id", Text),
        Column("avg_matching_days_per_year", Integer, nullable=False),
        Column("geom", StoredGeometry("MULTIPOLYGON"), nullable=False),
        PrimaryKeyConstraint("station_id", name="weather_station_days_pkey"),
    )
    days_per_year = cast(func.count(), Numeric) / func.count(distinct(OBSERVATIONS.c.observation_year))
    matching_days = (
        select(OBSERVATIONS.c.station_id, cast(func.floor(days_per_year), Integer).label("days"))
        .where(OBSERVATIONS.c.tmin > -100, OBSERVATIONS.c.tmax < 300)
        .group_by(OBSERVATIONS.c.station_id).subquery()
    )
    op.get_bind().execute(insert(layer).from_select(
        ["station_id", "avg_matching_days_per_year", "geom"],
        select(AREAS.c.station_id, matching_days.c.days, AREAS.c.geom)
        .join(matching_days, matching_days.c.station_id == AREAS.c.station_id),
    ))
    op.create_index("weather_station_days_geom_idx", "weather_station_days", ["geom"], postgresql_using="gist")
