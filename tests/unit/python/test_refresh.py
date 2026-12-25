"""Refresh commands work with controlled processes, sources, and dates."""

import argparse
import datetime as dt
import gzip
import io
import json
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import refresh

TODAY = dt.date(2026, 5, 1)
STATION_RECORD = "US000000001  39.5000  -98.5000  100.0 KS TOPEKA\n"
POSTAL_URL = "https://postalpro.usps.com/files/zip_locale_detail.xlsx"
POSTAL_HEADER = (
    "AREA NAME,DISTRICT NAME,DISTRICT NO,DELIVERY ZIPCODE,LOCALE NAME,PHYSICAL DELV ADDR,"
    "PHYSICAL CITY,PHYSICAL STATE,PHYSICAL ZIP,PHYSICAL ZIP 4\n"
)


class FakeProcess:
    """A finished loader process with fixed output."""

    def __init__(self, output=b"", return_code=0):
        self.stdout = io.BytesIO(output)
        self.returncode = return_code
        self.args = ["loader"]

    def __enter__(self):
        return self

    def __exit__(self, *exception_details):
        self.stdout.close()

    def wait(self):
        return self.returncode


@dataclass
class FakeSystem:
    """Record commands and answer them without containers or network access."""

    pages: dict = field(default_factory=dict)
    downloads: dict = field(default_factory=dict)
    container_output: str = ""
    geocoder_response: str = ""
    loader_return_code: int = 0
    failing_sql: str = ""
    commands: list = field(default_factory=list)
    database_calls: list = field(default_factory=list)

    @property
    def runtime(self):
        return refresh.Runtime(run=self.run, spawn=self.spawn, today=lambda: TODAY)

    def run(self, command, **options):
        self.commands.append(command)
        if command[0] == "awk":
            return subprocess.run(command, **options)
        if command[: len(refresh.PSQL)] == refresh.PSQL:
            return self.run_database(command[len(refresh.PSQL):], options)
        if command[0] == "curl":
            return self.run_download(command)
        if command[0] == "docker":
            return self.run_container(command)
        if "nominatim" in command:
            return subprocess.CompletedProcess(command, 0, self.geocoder_response)
        if command[1].endswith("upload_us_zip_codes_data.sh"):
            self.database_calls.append(("postal", Path(command[2]).read_text()))
            return subprocess.CompletedProcess(command, 0)
        raise AssertionError(f"Unexpected command: {command}")

    def run_database(self, arguments, options):
        source = options.get("stdin")
        content = source.read() if source else options.get("input")
        self.database_calls.append((arguments, content))
        if self.failing_sql and self.failing_sql in " ".join(arguments):
            raise subprocess.CalledProcessError(3, arguments)
        return subprocess.CompletedProcess(arguments, 0)

    def run_download(self, command):
        url = command[-1]
        if "--output" not in command:
            return subprocess.CompletedProcess(command, 0, self.pages[url])
        if url in self.downloads:
            Path(command[command.index("--output") + 1]).write_bytes(self.downloads[url])
        return subprocess.CompletedProcess(command, 0)

    def run_container(self, command):
        mounts = [part for part in command if part.startswith("type=bind") and "target=/output" in part]
        if mounts:
            output = Path(mounts[0].split("source=")[1].split(",")[0])
            filename = next(part for part in command if part.startswith("/output/")).split("/")[-1]
            write_tiles(output / filename, row_count=1)
        return subprocess.CompletedProcess(command, 0, self.container_output)

    def spawn(self, command, **options):
        self.commands.append(command)
        if command[0] == "gzip":
            return subprocess.Popen(command, **options)
        return FakeProcess(b"shape rows", self.loader_return_code)


def write_tiles(path, row_count):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE tiles (tile_data BLOB)")
        connection.executemany("INSERT INTO tiles VALUES (?)", [(b"tile",)] * row_count)


def write_weather(path, *rows):
    path.write_bytes(gzip.compress("".join(f"{row}\n" for row in rows).encode()))
    return path


def refresh_options(cache, **changes):
    options = dict(cache=cache, from_year=2025, through_year=2025, tiger_year=2025, offline=True)
    return argparse.Namespace(**{**options, **changes})


def tile_options(cache, output, **changes):
    options = dict(cache=cache, output=output, tiger_year=2025, offline=True)
    return argparse.Namespace(**{**options, **changes})


def postal_options(cache, **changes):
    options = dict(cache=cache, url=POSTAL_URL, offline=True)
    return argparse.Namespace(**{**options, **changes})


@pytest.fixture
def system():
    return FakeSystem()


@pytest.fixture
def cached_sources(tmp_path):
    (tmp_path / "ghcnd-stations.txt").write_text(STATION_RECORD)
    write_weather(tmp_path / "2025.csv.gz", "US000000001,20250101,TMAX,200,,,S,")
    for code, region, _ in refresh.SHAPES:
        (tmp_path / f"tl_2025_{region}_{code.lower()}.zip").write_bytes(b"shape")
    (tmp_path / "tl_2025_us_internationalboundary.zip").write_bytes(b"shape")
    (tmp_path / "ne_10m_admin_0_countries.zip").write_bytes(b"shape")
    return tmp_path


def database_arguments(system):
    return [" ".join(arguments) for arguments, _ in system.database_calls]


def test_latest_year_ignores_releases_after_today(system):
    system.pages["listing"] = "year-2024 year-2026 year-2027"
    assert refresh.latest_year(system.runtime, "listing", r"year-(\d{4})") == 2026


def test_latest_year_rejects_a_listing_without_releases(system):
    system.pages["listing"] = "maintenance"
    with pytest.raises(ValueError, match="No releases found at listing"):
        refresh.latest_year(system.runtime, "listing", r"year-(\d{4})")


def test_fetch_stores_a_new_source_and_describes_it(system, tmp_path):
    system.downloads["https://example.test/source.csv"] = b"content"
    path, receipt = refresh.fetch(system.runtime, "https://example.test/source.csv", tmp_path, False)
    assert path.read_bytes() == b"content"
    assert (receipt["url"], receipt["bytes"]) == ("https://example.test/source.csv", 7)


def test_fetch_keeps_the_cached_source_when_it_is_current(system, tmp_path):
    (tmp_path / "source.csv").write_bytes(b"cached")
    path, _ = refresh.fetch(system.runtime, "https://example.test/source.csv", tmp_path, False)
    assert path.read_bytes() == b"cached"
    assert "--time-cond" in system.commands[0]


def test_offline_fetch_uses_no_network_and_rejects_a_missing_source(system, tmp_path):
    with pytest.raises(ValueError, match="Missing cached source"):
        refresh.fetch(system.runtime, "https://example.test/source.csv", tmp_path, True)
    assert system.commands == []


def test_load_year_keeps_only_valid_united_states_temperatures(system, tmp_path):
    archive = write_weather(
        tmp_path / "2025.csv.gz",
        "US000000001,20250101,TMAX,200,,,S,",
        "US000000001,20250101,TMAX,999,,X,S,",
        "US000000001,20250101,TMIN,-9999,,,S,",
        "US000000001,20250101,PRCP,5,,,S,",
        "CA000000001,20250101,TMAX,220,,,S,",
    )
    refresh.load_year(system.runtime, archive, 2025, "stage")
    copied, summarized = system.database_calls
    assert copied[1] == b"US000000001,20250101,200\n"
    assert "INSERT INTO stage.temperature_observations_by_year" in " ".join(summarized[0])


def test_load_year_rejects_a_reading_from_another_year(system, tmp_path):
    archive = write_weather(tmp_path / "2025.csv.gz", "US000000001,20240101,TMAX,200,,,S,")
    with pytest.raises(subprocess.CalledProcessError):
        refresh.load_year(system.runtime, archive, 2025, "stage")
    assert system.database_calls == []


def test_load_year_rejects_a_damaged_archive(system, tmp_path):
    archive = tmp_path / "2025.csv.gz"
    archive.write_bytes(b"not a gzip archive")
    with pytest.raises(subprocess.CalledProcessError):
        refresh.load_year(system.runtime, archive, 2025, "stage")
    assert system.database_calls == []


def test_load_shape_reports_a_failed_conversion(system, tmp_path):
    system.loader_return_code = 2
    with pytest.raises(subprocess.CalledProcessError):
        refresh.load_shape(system.runtime, tmp_path / "county.zip", "us_counties", "stage")


def test_refresh_publishes_in_one_transaction_then_drops_staging(system, cached_sources):
    refresh.refresh(system.runtime, refresh_options(cached_sources))
    arguments = database_arguments(system)
    assert arguments[0].startswith("-c CREATE SCHEMA map_import_")
    publication = next(index for index, call in enumerate(arguments) if "tiger_year=2025" in call)
    assert arguments[publication].startswith("-1 ")
    assert "DROP SCHEMA" in arguments[publication + 1]
    assert "map_refresh_status" in arguments[-1]


def test_refresh_loads_every_boundary_into_the_staging_schema(system, cached_sources):
    refresh.refresh(system.runtime, refresh_options(cached_sources))
    stage = database_arguments(system)[0].split()[-1]
    conversions = [command for command in system.commands if "PGDump" in command]
    loaded_tables = {command[command.index("-nln") + 1] for command in conversions}
    assert loaded_tables == {table for _, _, table in refresh.SHAPES} | {"countries"}
    assert all(f"SCHEMA={stage}" in command for command in conversions)
    loaded_rows = [content for _, content in system.database_calls if content == b"shape rows"]
    assert len(loaded_rows) == len(conversions)


def test_refresh_loads_the_weather_stations(system, cached_sources):
    refresh.refresh(system.runtime, refresh_options(cached_sources))
    stage = database_arguments(system)[0].split()[-1]
    station_rows = [
        content for arguments, content in system.database_calls
        if f"\\copy {stage}.weather_stations" in " ".join(arguments)
    ]
    assert station_rows == [b"US000000001,39.5000,-98.5000,100.0,KS,TOPEKA,,\r\n"]


def test_publication_installs_the_weather_tile_function(system, cached_sources):
    refresh.refresh(system.runtime, refresh_options(cached_sources))
    publication = next(
        content for arguments, content in system.database_calls if "tiger_year=2025" in " ".join(arguments)
    )
    assert b"CREATE OR REPLACE FUNCTION public.get_ws_days_by_temp_range" in publication


def test_refresh_uses_the_newest_releases_by_default(system, cached_sources):
    system.pages[f"{refresh.NOAA}/by_year/"] = 'href="2025.csv.gz"'
    system.pages[f"{refresh.TIGER}/"] = 'href="TIGER2025/"'
    refresh.refresh(system.runtime, refresh_options(cached_sources, through_year=None, tiger_year=None))
    assert any("tiger_year=2025" in call for call in database_arguments(system))


def test_failed_refresh_drops_staging_without_publishing(system, cached_sources):
    system.failing_sql = "daily_readings FROM STDIN"
    with pytest.raises(subprocess.CalledProcessError):
        refresh.refresh(system.runtime, refresh_options(cached_sources))
    arguments = database_arguments(system)
    assert "DROP SCHEMA" in arguments[-1]
    assert not any("tiger_year=" in call for call in arguments)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"from_year": 2026}, "Weather years"),
        ({"through_year": 2027}, "Weather years"),
        ({"tiger_year": 2006}, "TIGER year"),
    ],
)
def test_refresh_rejects_unsupported_years_before_loading(system, tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        refresh.refresh(system.runtime, refresh_options(tmp_path, **changes))
    assert system.database_calls == []


def test_tile_release_contains_every_archive_and_its_configuration(system, cached_sources, tmp_path):
    output = tmp_path / "releases" / "first"
    refresh.build_tiles(system.runtime, tile_options(cached_sources, output))
    names = {name for name, *_ in refresh.TILESETS}
    assert set(json.loads((output / "config.json").read_text())["data"]) == names
    assert set(json.loads((output / "sources.json").read_text())) == names
    assert {path.stem for path in output.glob("*.mbtiles")} == names


def test_tile_layers_use_the_same_names_as_the_database_layers(system, cached_sources, tmp_path):
    refresh.build_tiles(system.runtime, tile_options(cached_sources, tmp_path / "release"))
    layers = {command[command.index("-nln") + 1] for command in system.commands if "-nln" in command}
    assert layers == {"us_counties", "us_states", "us_zipcodes", "us_coastline", "countries", "us_border"}


def test_the_default_tile_configuration_uses_the_release_names():
    configuration = json.loads((refresh.DATA / "config.json").read_text())
    assert set(configuration["data"]) == {name for name, *_ in refresh.TILESETS}


def test_tile_release_never_replaces_an_existing_release(system, tmp_path):
    output = tmp_path / "release"
    output.mkdir()
    (output / "config.json").write_text("existing")
    with pytest.raises(ValueError, match="Choose a new directory"):
        refresh.build_tiles(system.runtime, tile_options(tmp_path, output))
    assert (output / "config.json").read_text() == "existing"


def test_empty_tile_archive_is_not_published(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    write_tiles(bundle / "us-states.mbtiles", row_count=0)
    with pytest.raises(ValueError, match="No vector tiles in us-states.mbtiles"):
        refresh.publish_tiles(bundle, tmp_path / "release", {"us-states": {}})
    assert not (tmp_path / "release").exists()


def test_postal_codes_regain_leading_zeros(system, tmp_path):
    (tmp_path / "zip_locale_detail.xlsx").write_bytes(b"workbook")
    system.container_output = POSTAL_HEADER + "AREA,DISTRICT,1,501,HOLTSVILLE,1 MAIN,HOLTSVILLE,NY,501,12\n"
    refresh.load_postal(system.runtime, postal_options(tmp_path))
    row = system.database_calls[0][1].splitlines()[1].split(",")
    assert (row[4], row[9], row[10]) == ("00501", "00501", "0012")


def test_postal_workbook_is_found_on_the_official_page(system, tmp_path):
    system.pages[refresh.POSTALPRO] = '<a href="/files/zip_locale_detail.xlsx">'
    system.downloads[POSTAL_URL] = b"workbook"
    system.container_output = POSTAL_HEADER
    refresh.load_postal(system.runtime, postal_options(tmp_path, url=None, offline=False))
    assert (tmp_path / "zip_locale_detail.xlsx").read_bytes() == b"workbook"


@pytest.mark.parametrize(
    ("container_output", "message"),
    [
        ("AREA NAME\nAREA\n", "Missing PostalPro fields"),
        (POSTAL_HEADER + "AREA,DISTRICT,1,ABC,TOWN,1 MAIN,TOWN,NY,501,12\n", "Invalid delivery ZIP on workbook row 2"),
    ],
)
def test_invalid_postal_workbook_is_not_loaded(system, tmp_path, container_output, message):
    (tmp_path / "zip_locale_detail.xlsx").write_bytes(b"workbook")
    system.container_output = container_output
    with pytest.raises(ValueError, match=message):
        refresh.load_postal(system.runtime, postal_options(tmp_path))
    assert system.database_calls == []


def test_postal_source_must_be_official_and_linked(system, tmp_path):
    with pytest.raises(ValueError, match="official HTTPS"):
        refresh.load_postal(system.runtime, postal_options(tmp_path, url="https://example.test/a.xlsx"))
    system.pages[refresh.POSTALPRO] = "maintenance"
    with pytest.raises(ValueError, match="No ZIP Locale workbook"):
        refresh.load_postal(system.runtime, postal_options(tmp_path, url=None))


def test_geocoder_status_compares_both_dates(system, capsys):
    system.geocoder_response = json.dumps({"status": 0, "data_updated": "2026-04-30T00:00:00+00:00"})
    system.pages["https://example.test/updates/state.txt"] = "timestamp=2026-05-01T00\\:00\\:00Z\n"
    refresh.main(system.runtime, ["geocoder-status", "--replication-url", "https://example.test/updates/"])
    assert json.loads(capsys.readouterr().out) == {
        "geocoder_data_updated": "2026-04-30T00:00:00+00:00",
        "upstream_through": "2026-05-01T00:00:00Z",
    }


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ({"status": 700, "message": "Database connection failed"}, "Database connection failed"),
        ({"status": 0, "data_updated": "2026-04-30"}, "no update timestamp"),
    ],
)
def test_geocoder_status_reports_an_unusable_answer(system, response, message):
    system.geocoder_response = json.dumps(response)
    system.pages["https://example.test/state.txt"] = "sequenceNumber=1\n"
    with pytest.raises(ValueError, match=message):
        refresh.geocoder_status(system.runtime, "https://example.test")


def test_status_command_reads_the_published_coverage(system):
    refresh.main(system.runtime, ["status"])
    assert "FROM public.map_refresh_status" in database_arguments(system)[0]


@pytest.mark.parametrize(
    "arguments",
    [["run", "--offline"], ["tiles", "--offline", "--output", "release"], ["postal", "--offline"]],
)
def test_offline_commands_require_a_recorded_release(system, arguments):
    with pytest.raises(SystemExit):
        refresh.main(system.runtime, arguments)
    assert system.commands == []


def test_command_line_runs_each_loader(system, cached_sources, tmp_path):
    cache = str(cached_sources)
    (cached_sources / "zip_locale_detail.xlsx").write_bytes(b"workbook")
    system.container_output = POSTAL_HEADER
    refresh.main(system.runtime, ["postal", "--offline", "--cache", cache, "--url", POSTAL_URL])
    refresh.main(system.runtime, ["tiles", "--offline", "--cache", cache, "--tiger-year", "2025",
                                  "--output", str(tmp_path / "release")])
    refresh.main(system.runtime, ["run", "--offline", "--cache", cache, "--from-year", "2025",
                                  "--through-year", "2025", "--tiger-year", "2025"])
    assert (tmp_path / "release" / "config.json").is_file()
    assert "map_refresh_status" in database_arguments(system)[-1]
