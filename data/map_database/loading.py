"""Load new map data into temporary tables and publish it in one transaction."""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from itertools import islice
from typing import Any, TypeAlias, TypedDict

from sqlalchemy import FromClause, Insert, Table, Text, and_, bindparam, delete, exists, func, insert, not_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.orm import Session

from .errors import MapDatabaseError
from .geometry import WGS84, StoredGeometry
from .models import (
    CENTROIDS, Base, Country, MapRefreshStatus, PostalCode, SalesTax, TemperatureObservation, UsCounty, UsZipcode,
    WeatherStation, WeatherStationArea, WeatherStationDays,
)
from .weather import areas_query, create_temporary, days_query, outline_query, sites_query

BOUNDARY_BATCH = 100
RECORD_BATCH = 20_000
OPTIONAL_LAYER = Country

# One row to load: a value for each column.
Record: TypeAlias = dict[str, object]


class StationDay(TypedDict):
    """The extreme temperatures of one station and date, in tenths of a degree Celsius."""

    station_id: str
    observation_date: dt.date
    observation_year: int
    tmax: int
    tmin: int


def insert_batches(session: Session, statement: Insert, rows: Iterable[Mapping[str, Any]], batch_size: int) -> int:
    """Insert the rows without holding all of them in memory, and return their number."""
    remaining = iter(rows)
    count = 0
    while batch := list(islice(remaining, batch_size)):
        session.execute(statement, batch)
        count += len(batch)
    return count


def merge(session: Session, model: type[Base], source: FromClause) -> None:
    """Make a table hold exactly the source rows, and write only the rows that differ."""
    table = model.__table__
    names = table.columns.keys()
    key = list(table.primary_key.columns)
    key_names = [column.name for column in key]
    removed = select(*key).except_(select(*(source.c[name] for name in key_names))).subquery()
    session.execute(delete(table).where(and_(*(column == removed.c[column.name] for column in key))))
    changed = select(*(source.c[name] for name in names)).except_(select(*table.columns)).subquery()
    # Rows in key order keep the writes to the primary key index together.
    ordered = select(*changed.columns).order_by(*(changed.c[name] for name in key_names))
    statement = upsert(table).from_select(names, ordered)
    session.execute(statement.on_conflict_do_update(
        index_elements=key,
        set_={name: statement.excluded[name] for name in names if name not in key_names},
    ))


class MapLoader:
    """Write access to the map database while its lock is held.

    The session holds the temporary tables, so it must keep one connection.
    """

    def __init__(self, session: Session, applied_migrations: Sequence[str]) -> None:
        self.session = session
        self.applied_migrations = applied_migrations
        self.staged: dict[type[Base], Table] = {}
        self.reading_tables: list[Table] = []

    def stored_years(self) -> list[int]:
        with self.session.begin():
            return sorted(self.session.scalars(select(TemperatureObservation.observation_year).distinct()))

    def _stage(self, model: type[Base], name: str | None = None) -> Table:
        name = name or f"staged_{model.__table__.name}"
        return create_temporary(self.session, name, select(*model.__table__.columns).limit(0))

    def _stage_shapes(self, model: type[Base], records: Iterable[Mapping[str, Any]], batch_size: int) -> int:
        """Load records that have the fields of the model and a shape as well-known text."""
        with self.session.begin():
            table = self._stage(model)
            shape = func.ST_GeomFromText(bindparam("shape", type_=Text), WGS84, type_=table.c.geom.type)
            count = insert_batches(self.session, insert(table).values(geom=shape), records, batch_size)
        self.staged[model] = table
        return count

    def stage_stations(self, stations: Iterable[Mapping[str, Any]]) -> None:
        located = ({**station, "shape": f"POINT({station['longitude']} {station['latitude']})"} for station in stations)
        if not self._stage_shapes(WeatherStation, located, RECORD_BATCH):
            raise MapDatabaseError("The station list has no stations in the United States")

    def stage_boundary(self, model: type[Base], records: Iterable[Record]) -> None:
        self._stage_shapes(model, records, BOUNDARY_BATCH)

    def stage_readings(self, year: int, readings: Iterable[StationDay]) -> None:
        """Load the partial station days of one year. The same day can occur more than once."""
        with self.session.begin():
            table = self._stage(TemperatureObservation, f"staged_readings_{year}")
            count = insert_batches(self.session, insert(table), readings, RECORD_BATCH)
        if not count:
            raise MapDatabaseError(f"No quality-checked U.S. temperature readings in {year}")
        self.reading_tables.append(table)

    def _stage_observations(self) -> None:
        """Combine the partial station days of all years."""
        table = self._stage(TemperatureObservation)
        for readings in self.reading_tables:
            day = readings.c.station_id, readings.c.observation_date, readings.c.observation_year
            self.session.execute(insert(table).from_select(
                ["station_id", "observation_date", "observation_year", "tmax", "tmin"],
                select(*day, func.max(readings.c.tmax), func.min(readings.c.tmin)).group_by(*day),
            ))
        self.staged[TemperatureObservation] = table

    def publish(self, tiger_year: int, sources: Mapping[str, Mapping[str, object]]) -> None:
        """Replace the served map with the staged data, or leave it unchanged after a failure."""
        with self.session.begin():
            self._stage_observations()
        with self.session.begin():
            self._reject_older_observations()
            for model, table in self.staged.items():
                merge(self.session, model, table)
            self._publish_centroids()
            self._publish_weather()
            self._check_layers()
            self._publish_status(tiger_year, sources)

    def _reject_older_observations(self) -> None:
        staged_end = self.session.scalar(select(func.max(self.staged[TemperatureObservation].c.observation_date)))
        published_end = self.session.scalar(select(MapRefreshStatus.observation_end))
        if published_end is not None and staged_end < published_end:
            raise MapDatabaseError("The refresh would move weather data backwards")

    def _publish_centroids(self) -> None:
        for centroid, boundary, label in CENTROIDS:
            point = func.ST_Centroid(boundary.geom, type_=StoredGeometry("POINT"))
            name = centroid.__table__.columns.keys()[-1]
            merge(self.session, centroid, select(
                boundary.gid, point.label("geom"), boundary.__table__.c[label].label(name),
            ).subquery())

    def _publish_weather(self) -> None:
        outline = create_temporary(self.session, "weather_outline", outline_query(), spatial=True)
        sites = create_temporary(self.session, "weather_sites", sites_query(outline), spatial=True)
        areas = create_temporary(self.session, "weather_areas", areas_query(outline, sites))
        merge(self.session, WeatherStationArea, areas)
        publish_weather_days(self.session)

    def _check_layers(self) -> None:
        required = [model for model in self.staged if model is not OPTIONAL_LAYER] + [WeatherStationArea]
        for model in required:
            if not self.session.scalar(select(exists(select(*model.__table__.primary_key.columns)))):
                raise MapDatabaseError(f"The required map layer {model.__table__.name} is empty")
        area = WeatherStationArea.geom
        if self.session.scalar(select(exists().where(or_(func.ST_IsEmpty(area), not_(func.ST_IsValid(area)))))):
            raise MapDatabaseError("The weather layer has invalid geometry")

    def _publish_status(self, tiger_year: int, sources: Mapping[str, Mapping[str, object]]) -> None:
        day = TemperatureObservation.observation_date
        rows, start, end = self.session.execute(select(func.count(), func.min(day), func.max(day))).one()
        status = self.session.get(MapRefreshStatus, True) or MapRefreshStatus(singleton=True)
        status.refreshed_at = func.now()
        status.tiger_year = tiger_year
        status.temperature_rows = rows
        status.observation_start = start
        status.observation_end = end
        status.counties = self.session.scalar(select(func.count()).select_from(UsCounty))
        status.weather_areas = self.session.scalar(select(func.count()).select_from(WeatherStationArea))
        status.sources = sources
        self.session.add(status)

    def replace_postal_codes(self, records: Iterable[Record]) -> int:
        """Replace the ZIP code records and return their number."""
        with self.session.begin():
            self.session.execute(delete(PostalCode))
            numbered = ({"id": number, **record} for number, record in enumerate(records, 1))
            count = insert_batches(self.session, insert(PostalCode), numbered, RECORD_BATCH)
            if not count:
                raise MapDatabaseError("No ZIP code records found")
        return count

    def replace_sales_taxes(self, records: Iterable[Record]) -> int:
        """Replace the sales tax records, add the shape of each ZIP code, and return their number."""
        with self.session.begin():
            if not self.session.scalar(select(exists(select(UsZipcode.gid)))):
                raise MapDatabaseError("Load the ZIP code boundaries before the sales taxes: us_zipcodes is empty")
            self.session.execute(delete(SalesTax))
            numbered = ({"id": number, **record} for number, record in enumerate(records, 1))
            count = insert_batches(self.session, insert(SalesTax), numbered, RECORD_BATCH)
            if not count:
                raise MapDatabaseError("No sales tax records found")
            self.session.execute(
                update(SalesTax).where(SalesTax.zipcode == UsZipcode.zcta5ce20).values(geom=UsZipcode.geom),
                execution_options={"synchronize_session": False},
            )
        return count


def publish_weather_days(session: Session) -> None:
    merge(session, WeatherStationDays, days_query().subquery())
