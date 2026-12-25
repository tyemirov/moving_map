"""Build the weather layer from the published stations and observations."""

from typing import Any

from sqlalchemy import (
    FromClause, Index, Integer, Numeric, Select, Table, cast, distinct, exists, func, not_, select,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTableAs

from .geometry import WEB_MERCATOR, WGS84, StoredGeometry
from .models import Country, TemperatureObservation, WeatherStation, WeatherStationArea

# The map counts the days between these temperatures, in tenths of a degree Celsius.
COLDEST = -100
WARMEST = 300
POLYGONS = 3
# Web Mercator cannot show the poles.
LATITUDE_LIMIT = 85
PROJECTED = StoredGeometry(srid=WEB_MERCATOR)


def create_temporary(session: Session, name: str, query: Select[Any], spatial: bool = False) -> Table:
    """Store the rows of a query for the rest of the session and return the new table."""
    creation = CreateTableAs(query, name, temporary=True)
    session.execute(creation)
    if spatial:
        Index(f"{name}_geom_idx", creation.table.c.geom, postgresql_using="gist").create(session.connection())
    return creation.table


def outline_query() -> Select[Any]:
    polygons = func.ST_CollectionExtract(func.ST_MakeValid(Country.geom), POLYGONS)
    return select(
        func.ST_Subdivide(func.ST_Transform(polygons, WEB_MERCATOR), type_=PROJECTED).label("geom")
    ).where(Country.adm0_a3 == "USA")


def sites_query(outline: FromClause) -> Select[Any]:
    """Select one station for each site. Several NOAA station IDs can share a site.

    The station with the most observations wins, then the first station ID, so the areas are repeatable.
    """
    coverage = (
        select(TemperatureObservation.station_id, func.count().label("readings"))
        .group_by(TemperatureObservation.station_id).cte("coverage")
    )
    projected = (
        select(WeatherStation.station_id, coverage.c.readings,
               func.ST_Transform(WeatherStation.geom, WEB_MERCATOR, type_=PROJECTED).label("geom"))
        .join(coverage, coverage.c.station_id == WeatherStation.station_id)
        .where(func.abs(WeatherStation.latitude) < LATITUDE_LIMIT).cte("projected")
    )
    position = func.ST_X(projected.c.geom), func.ST_Y(projected.c.geom)
    return (
        select(projected.c.station_id, projected.c.geom).ext(distinct_on(*position))
        .where(exists().where(func.ST_Intersects(outline.c.geom, projected.c.geom)))
        .order_by(*position, projected.c.readings.desc(), projected.c.station_id)
    )


def areas_query(outline: FromClause, sites: FromClause) -> Select[Any]:
    """Give each site the part of the outline that is nearest to it."""
    extent = select(cast(func.ST_Extent(outline.c.geom), StoredGeometry(srid=-1))).scalar_subquery()
    diagram = func.ST_VoronoiPolygons(func.ST_Collect(sites.c.geom), 0.0, extent)
    cells = select(func.ST_Dump(diagram).geom.label("geom")).cte("cells")
    pieces = (
        select(sites.c.station_id, func.ST_Intersection(cells.c.geom, outline.c.geom).label("geom"))
        .select_from(cells)
        .join(sites, func.ST_Covers(cells.c.geom, sites.c.geom))
        .join(outline, func.ST_Intersects(cells.c.geom, outline.c.geom)).cte("pieces")
    )
    joined = func.ST_CollectionExtract(func.ST_UnaryUnion(func.ST_Collect(pieces.c.geom)), POLYGONS)
    merged = select(pieces.c.station_id, joined.label("geom")).group_by(pieces.c.station_id).cte("merged")
    area = func.ST_Multi(func.ST_Transform(merged.c.geom, WGS84), type_=StoredGeometry("MULTIPOLYGON"))
    return select(merged.c.station_id, area.label("geom")).where(not_(func.ST_IsEmpty(merged.c.geom)))


def days_query() -> Select[Any]:
    """Average the matching days per year of each station. Stations without a matching day have no row."""
    days_per_year = cast(func.count(), Numeric) / func.count(distinct(TemperatureObservation.observation_year))
    matching_days = (
        select(TemperatureObservation.station_id, cast(func.floor(days_per_year), Integer).label("days"))
        .where(TemperatureObservation.tmin > COLDEST, TemperatureObservation.tmax < WARMEST)
        .group_by(TemperatureObservation.station_id).subquery()
    )
    return (
        select(WeatherStationArea.station_id, matching_days.c.days.label("avg_matching_days_per_year"),
               WeatherStationArea.geom)
        .join(matching_days, matching_days.c.station_id == WeatherStationArea.station_id)
    )
