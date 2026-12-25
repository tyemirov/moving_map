"""Preparation gives an empty and a populated database the same shape and keeps every record."""

import time

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Column, Integer, MetaData, Numeric, String, Table, inspect, select

from former_database import AREA, FORMER_SOURCES, STATION, baseline_tables, create_former_database
from map_database.models import CENTROIDS, AppliedMigration, Base, MapRefreshStatus, WeatherStationDays

MIGRATION_IDS = ["baseline", "centroid_tables", "weather_station_days", "source_records", "unused_weather_index"]
WAIT_SECONDS = 60
TABLES = Base.metadata.tables


@pytest.fixture
def former(create_database):
    database = create_database()
    create_former_database(database)
    return database


def migrations(database):
    with database.session() as session:
        return list(session.scalars(select(AppliedMigration.migration_id).order_by(AppliedMigration.applied_at)))


def shape(database):
    """Describe what the ORM comparison leaves out."""
    with database.engine.connect() as connection:
        found = inspect(connection)
        return {
            name: ({column["name"]: str(column["type"]) for column in found.get_columns(name)},
                   found.get_pk_constraint(name), sorted(rule["name"] for rule in found.get_check_constraints(name)),
                   sorted(index["name"] for index in found.get_indexes(name)))
            for name in TABLES
        }


def model_differences(database):
    def include(name, kind, _):
        return kind != "table" or name in TABLES

    with database.engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_name": include, "compare_type": True})
        differences = compare_metadata(context, Base.metadata)
        # Alembic does not report a limit that only one side has.
        for name, table in TABLES.items():
            found = {column["name"]: column["type"] for column in inspect(connection).get_columns(name)}
            differences += [
                (name, column.name) for column in table.columns if isinstance(column.type, (String, Numeric))
                and str(found[column.name]) != column.type.compile(dialect=connection.dialect)
            ]
        return differences


def test_empty_and_populated_databases_get_the_current_shape(create_database, former):
    empty = create_database()
    empty.succeed("prepare")
    former.succeed("prepare")
    for database in (empty, former):
        assert model_differences(database) == []
        assert migrations(database) == MIGRATION_IDS
    assert shape(empty) == shape(former)
    assert "No map data is published" in empty.succeed("status")


def test_populated_database_keeps_every_record(former):
    kept = {name: former.rows(table) for name, table in baseline_tables().tables.items() if name != "map_refresh_status"}
    centroids = {centroid: former.rows(centroid) for centroid, _, _ in CENTROIDS}
    (status,) = former.rows(MapRefreshStatus)
    former.succeed("prepare")
    assert {name: former.rows(TABLES[name]) for name in kept} == kept
    assert all(centroids.values())
    assert {centroid: former.rows(centroid) for centroid in centroids} == centroids
    (migrated,) = former.rows(MapRefreshStatus)
    assert migrated[:-1] == status[:-1]
    expected_years = {"2025.csv.gz": 2025, "tl_2026_us_county.zip": 2026}
    for filename, source in FORMER_SOURCES.items():
        record = {field: value for field, value in source.items() if field != "sha256"}
        if filename in expected_years:
            record["release_year"] = expected_years[filename]
        assert migrated[-1][filename] == record


def test_populated_database_gets_the_former_weather_value(former):
    former.succeed("prepare")
    # Four of the days match in two years. The station without observations has no value.
    assert former.rows(WeatherStationDays) == [(STATION, 2, AREA.removeprefix("SRID=4326;"))]


def test_repeated_preparation_changes_nothing(former):
    former.succeed("prepare")
    before = former.snapshot()
    former.succeed("prepare")
    assert former.snapshot() == before


def test_killed_preparation_continues_at_the_first_incomplete_migration(former):
    with former.session() as blocker:
        # The source record migration waits for this row.
        blocker.execute(select(MapRefreshStatus.singleton).with_for_update())
        process = former.start("prepare")
        deadline = time.monotonic() + WAIT_SECONDS
        while not inspect(former.engine).has_table("applied_migrations") or len(migrations(former)) < 3:
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
        process.kill()
        process.wait()
    first_entries = former.rows(AppliedMigration)
    assert migrations(former) == MIGRATION_IDS[:3]
    former.succeed("prepare")
    assert migrations(former) == MIGRATION_IDS
    assert set(first_entries) <= set(former.rows(AppliedMigration))


def test_unknown_table_shape_stops_before_any_change(create_database):
    database = create_database()
    counties = Table("us_counties", MetaData(), Column("id", Integer, primary_key=True), Column("aland", Integer),
                     Column("name", String), Column("awater", Numeric))
    counties.create(database.engine)
    output = database.fail("prepare")
    assert "us_counties.id is not expected" in output
    assert "us_counties.namelsad is missing" in output
    for name in ("aland", "name", "awater"):
        assert f"us_counties.{name} has another type" in output
    assert "us_counties has another primary key" in output
    assert not inspect(database.engine).has_table("applied_migrations")
