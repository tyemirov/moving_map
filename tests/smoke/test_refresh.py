"""The refresh publishes a complete release or leaves the served map unchanged."""

import datetime as dt
import shutil
import time
from pathlib import Path

import pytest
from sqlalchemy import Boolean, column, func, select, table

from map_database.models import (
    CENTROIDS, Country, MapRefreshStatus, TemperatureObservation, UsCounty, UsCoastline, WeatherStation,
    WeatherStationArea, WeatherStationDays,
)
from sources import LAYERS, SQUARE, TIGER_YEAR, pack_layers, write_layer, write_sources, write_weather

LOCKS = table("pg_locks", column("granted", Boolean))
WAIT_SECONDS = 120
ZIP_CODES = Path(__file__).resolve().parent / "fixtures" / "zip.csv"


def refresh_arguments(cache, from_year=2025):
    return ("run", "--offline", "--cache", cache, "--from-year", from_year, "--through-year", 2026,
            "--tiger-year", TIGER_YEAR)


@pytest.fixture(scope="module")
def released_sources(tmp_path_factory):
    return write_sources(tmp_path_factory.mktemp("sources"))


@pytest.fixture(scope="module")
def published(create_database, released_sources):
    """Refresh an empty database once."""
    database = create_database()
    database.succeed(*refresh_arguments(released_sources))
    return database


@pytest.fixture
def database(create_database, published):
    return create_database(published.name)


@pytest.fixture
def cache(released_sources, tmp_path):
    return shutil.copytree(released_sources, tmp_path / "cache")


def replace_layer(tmp_path, cache, stem, shape=None, definitions=None):
    layers = tmp_path / "layers"
    layers.mkdir()
    model, original_shape, values = next(layer[1:] for layer in LAYERS if layer[0] == stem)
    write_layer(layers, stem, model, original_shape if shape is None else shape, values, definitions)
    pack_layers(layers, cache)


def test_first_refresh_combines_the_readings_of_each_day(published):
    assert published.rows(TemperatureObservation) == [
        (dt.date(2025, 2, 28), "US000000001", 2025, 200, 20),
        (dt.date(2025, 3, 1), "US000000001", 2025, 210, 210),
        (dt.date(2026, 1, 1), "US000000001", 2026, 190, 10),
        (dt.date(2025, 2, 28), "US000000002", 2025, 100, 100),
        (dt.date(2026, 1, 1), "US000000002", 2026, 310, 310),
    ]


def test_first_refresh_loads_the_united_states_stations(published):
    assert published.rows(WeatherStation) == [
        ("US000000001", 39.5, -98.5, 100.0, "KS", "FIXTURE", 5.2, "NNW", "POINT(-98.5 39.5)"),
        ("US000000002", 39.5, -98.4, 100.0, "KS", "FIXTURE", None, None, "POINT(-98.4 39.5)"),
    ]


def test_first_refresh_keeps_the_boundary_fields_and_coordinates(published):
    multipolygon = SQUARE.replace("POLYGON ((", "MULTIPOLYGON(((").replace("))", ")))")
    (county,) = published.rows(UsCounty)
    assert county[0] == 1
    assert sorted(county[1].strip("MULTIPOLYGON()").split(",")) == sorted(multipolygon.strip("MULTIPOLYGON()").split(","))
    assert county[UsCounty.__table__.columns.keys().index("namelsad")] == "Fixture County"
    assert county[UsCounty.__table__.columns.keys().index("aland")] == 1000
    assert county[UsCounty.__table__.columns.keys().index("cbsafp")] is None
    assert published.rows(UsCoastline)[0][1] == "MULTILINESTRING((-99 39,-98 39.123456789012))"
    (country,) = published.rows(Country)
    assert float(country[Country.__table__.columns.keys().index("min_zoom")]) == 1.5


def test_first_refresh_labels_each_boundary_at_its_center(published):
    labels = {centroid.__table__.name: published.rows(centroid) for centroid, _, _ in CENTROIDS}
    assert labels["us_counties_centroid"] == [(1, "POINT(-98.5 39.5)", "Fixture County")]
    assert labels["us_zipcodes_centroid"] == [(1, "POINT(-98.5 39.5)", "00001")]
    assert all(len(rows) == 1 for rows in labels.values())


def test_first_refresh_publishes_the_weather_layer(published):
    # Station 1 has two matching days in 2025 and one in 2026. Station 2 has one day in 2025.
    assert [row[:2] for row in published.rows(WeatherStationDays)] == [("US000000001", 1), ("US000000002", 1)]


def test_first_refresh_gives_each_station_the_area_nearest_to_it(published):
    area = WeatherStationArea.geom
    limits = func.ST_XMin(area), func.ST_XMax(area), func.ST_YMin(area), func.ST_YMax(area), func.ST_Area(area)
    with published.session() as session:
        rows = session.execute(select(*limits).order_by(WeatherStationArea.station_id)).all()
    # The boundary is halfway between the stations at 98.5 and 98.4 degrees west.
    assert rows == [
        pytest.approx((-99, -98.45, 39, 40, 0.55), abs=1e-9), pytest.approx((-98.45, -98, 39, 40, 0.45), abs=1e-9),
    ]


def test_first_refresh_records_its_coverage_and_sources(published):
    (status,) = published.rows(MapRefreshStatus)
    assert status[2:8] == (TIGER_YEAR, 5, dt.date(2025, 2, 28), dt.date(2026, 1, 1), 1, 2)
    sources = status[8]
    assert len(sources) == 11
    assert sources["2025.csv.gz"].keys() == {"url", "bytes", "source_modified_utc", "release_year"}
    assert sources["2025.csv.gz"]["release_year"] == 2025
    assert sources["tl_2026_us_county.zip"]["release_year"] == TIGER_YEAR
    assert "release_year" not in sources["ghcnd-stations.txt"]


def test_repeated_refresh_changes_only_its_time(database, cache):
    before = database.snapshot()
    database.succeed(*refresh_arguments(cache))
    after = database.snapshot()
    (first,), (second,) = before.pop("map_refresh_status"), after.pop("map_refresh_status")
    assert first[1] < second[1]
    assert (first[2:8], after) == (second[2:8], before)


def test_next_release_corrects_removes_and_adds_observations(database, cache):
    write_weather(
        cache, 2026,
        ("US000000001", "20260101", "TMIN", 15, ""),
        ("US000000001", "20260101", "TMAX", 190, ""),
        ("US000000002", "20260102", "TMAX", 290, ""),
    )
    database.succeed(*refresh_arguments(cache))
    assert [row for row in database.rows(TemperatureObservation) if row[2] == 2026] == [
        (dt.date(2026, 1, 1), "US000000001", 2026, 190, 15),
        (dt.date(2026, 1, 2), "US000000002", 2026, 290, 290),
    ]
    (status,) = database.rows(MapRefreshStatus)
    assert status[3:6] == (5, dt.date(2025, 2, 28), dt.date(2026, 1, 2))


def truncate_archive(tmp_path, cache):
    archive = cache / "2026.csv.gz"
    archive.write_bytes(archive.read_bytes()[:-12])


def remove_valid_readings(tmp_path, cache):
    write_weather(cache, 2026, ("US000000001", "20260101", "TMAX", 999, "X"))


def add_field(tmp_path, cache):
    replace_layer(tmp_path, cache, "tl_2026_us_state", definitions={"newfield": "String(3)"})


def change_number_format(tmp_path, cache):
    replace_layer(tmp_path, cache, "ne_10m_admin_0_countries", definitions={"scalerank": "Real(4.1)"})


def remove_shapes(tmp_path, cache):
    replace_layer(tmp_path, cache, "tl_2026_us_county", shape="")


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (truncate_archive, "gzip"),
        (remove_valid_readings, "No quality-checked U.S. temperature readings in 2026"),
        (add_field, "newfield is not expected"),
        (change_number_format, "scalerank has 3 digits and 1 decimals instead of 1 and 0"),
        (remove_shapes, "The required map layer us_counties is empty"),
    ],
)
def test_damaged_release_leaves_the_map_unchanged(database, tmp_path, cache, damage, message):
    before = database.snapshot()
    damage(tmp_path, cache)
    assert message in database.fail(*refresh_arguments(cache))
    assert database.snapshot() == before


def test_older_release_leaves_the_map_unchanged(database, cache):
    with database.session() as session, session.begin():
        session.get(MapRefreshStatus, True).observation_end = dt.date(2026, 1, 2)
    before = database.snapshot()
    assert "would move weather data backwards" in database.fail(*refresh_arguments(cache))
    assert database.snapshot() == before


def test_refresh_never_removes_a_stored_year(database, cache):
    before = database.snapshot()
    output = database.fail(*refresh_arguments(cache, from_year=2026))
    assert "would remove these stored weather years: 2025" in output
    assert database.snapshot() == before


def wait_for_a_blocked_session(session, process):
    deadline = time.monotonic() + WAIT_SECONDS
    while not session.scalar(select(func.count()).select_from(LOCKS).where(LOCKS.c.granted.is_(False))):
        assert process.poll() is None, process.stdout.read()
        assert time.monotonic() < deadline
        session.rollback()
        time.sleep(0.2)


def test_readers_see_the_previous_map_and_other_writers_stop_during_publication(database, cache):
    write_weather(cache, 2026, ("US000000001", "20260103", "TMAX", 120, ""))
    before = database.snapshot()
    with database.session() as blocker, database.session() as observer:
        # The refresh writes its status last, so it waits here with every other change made.
        blocker.execute(select(MapRefreshStatus.singleton).with_for_update())
        process = database.start(*refresh_arguments(cache))
        wait_for_a_blocked_session(observer, process)
        assert database.snapshot() == before
        assert "Another command is using the downloads" in database.fail(*refresh_arguments(cache))
        assert "Another command is changing database" in database.fail("postal", "--file", ZIP_CODES)
        assert database.succeed("prepare")
        blocker.rollback()
        output, _ = process.communicate(timeout=WAIT_SECONDS)
    assert process.returncode == 0, output
    assert database.rows(MapRefreshStatus)[0][5] == dt.date(2026, 1, 3)
