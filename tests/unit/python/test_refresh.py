"""Refresh commands work with controlled processes, sources, and dates."""

import datetime as dt
import gzip
import json
import logging
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import refresh
from command_options import GeocoderStatusOptions, PostalOptions, RefreshOptions, TileOptions
from map_database.errors import MapDatabaseError
from map_database.models import Country, UsCounty
from tile_archive import Tile, write_archive

TODAY = dt.date(2026, 5, 1)
STATION_RECORD = "US000000001  39.5000  -98.5000  100.0 KS TOPEKA\n"
POSTAL_URL = "https://postalpro.usps.com/files/zip_locale_detail.xlsx"
POSTAL_HEADER = (
    "AREA NAME,DISTRICT NAME,DISTRICT NO,DELIVERY ZIPCODE,LOCALE NAME,PHYSICAL DELV ADDR,"
    "PHYSICAL CITY,PHYSICAL STATE,PHYSICAL ZIP,PHYSICAL ZIP 4\n"
)
CONFIGURATION = json.dumps({"name": "map-test", "services": {"timescale": {"environment": {
    "POSTGRES_DB": "map", "POSTGRES_USER": "owner", "POSTGRES_PASSWORD": "secret",
}}}})
STATUS = {"tiger_year": 2025, "observation_end": dt.date(2025, 1, 1)}


@dataclass
class FakeDatabase:
    """Record what the commands load, and answer as a prepared map database."""

    years: list = field(default_factory=list)
    status: dict | None = field(default_factory=lambda: STATUS)
    pending: list = field(default_factory=list)
    loaded: dict = field(default_factory=dict)
    published: list = field(default_factory=list)

    @property
    def applied_migrations(self):
        return self.pending

    @contextmanager
    def open_loader(self):
        yield self

    def prepare(self):
        return self.pending

    def read_status(self):
        return self.status

    def stored_years(self):
        return self.years

    def stage_boundary(self, model, records):
        self.loaded[model] = records

    def stage_stations(self, stations):
        self.loaded["stations"] = list(stations)

    def stage_readings(self, year, readings):
        self.loaded[year] = list(readings)

    def publish(self, tiger_year, sources):
        self.published.append((tiger_year, sources))

    def replace_postal_codes(self, records):
        self.loaded["postal"] = records
        return len(records)

    def replace_sales_taxes(self, records):
        self.loaded["taxes"] = records
        return len(records)


@dataclass
class FakeSystem:
    """Record commands and answer them without containers or network access."""

    pages: dict = field(default_factory=dict)
    downloads: dict = field(default_factory=dict)
    container_output: str = ""
    geocoder_response: str = ""
    tile_service: str = ""
    failing_program: str = ""
    commands: list = field(default_factory=list)
    database: FakeDatabase = field(default_factory=FakeDatabase)

    @property
    def runtime(self):
        return refresh.Runtime(
            run=self.run, spawn=self.spawn, today=lambda: TODAY, open_database=lambda settings: self.database,
        )

    def run(self, command, **options):
        self.commands.append(command)
        if self.failing_program and self.failing_program in command:
            raise subprocess.CalledProcessError(3, command)
        if command[0] == "awk":
            return subprocess.run(command, **options)
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, CONFIGURATION)
        if "ps" in command:
            return subprocess.CompletedProcess(command, 0, "timescale\npg_tileserv\n")
        if "port" in command:
            return subprocess.CompletedProcess(command, 0, self.tile_service if "7800" in command else "127.0.0.1:5432")
        if command[0] == "curl":
            return self.run_download(command)
        if command[0] == "docker":
            return self.run_container(command)
        if "nominatim" in command:
            return subprocess.CompletedProcess(command, 0, self.geocoder_response)
        if "vacuumdb" in command:
            return subprocess.CompletedProcess(command, 0)
        raise AssertionError(f"Unexpected command: {command}")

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
        return subprocess.Popen(command, **options)


def write_tiles(path, row_count):
    write_archive(path, [Tile(zoom_level=4, tile_column=column, tile_row=9, tile_data=b"tile")
                         for column in range(row_count)], {})


def write_weather(path, *rows):
    path.write_bytes(gzip.compress("".join(f"{row}\n" for row in rows).encode()))
    return path


def refresh_options(cache, **changes):
    options = dict(cache=cache, from_year=2025, through_year=2025, tiger_year=2025, offline=True)
    return RefreshOptions(**{**options, **changes})


def tile_options(cache, output, **changes):
    options = dict(cache=cache, output=output, tiger_year=2025, offline=True)
    return TileOptions(**{**options, **changes})


def postal_options(cache, **changes):
    options = dict(cache=cache, url=POSTAL_URL, offline=True, file=None)
    return PostalOptions(**{**options, **changes})


@pytest.fixture
def system(caplog):
    caplog.set_level(logging.INFO, "moving_map")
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


@pytest.fixture
def boundary_reads(monkeypatch):
    """Replace the shapefile conversion, which has its own tests."""
    monkeypatch.setattr(refresh, "read_boundaries", lambda runtime, path, model: path.name)


def test_latest_year_ignores_releases_after_today(system):
    system.pages["listing"] = "year-2024 year-2026 year-2027"
    assert refresh.latest_year(system.runtime, "listing", r"year-(\d{4})") == 2026


def test_latest_year_rejects_a_listing_without_releases(system):
    system.pages["listing"] = "maintenance"
    with pytest.raises(ValueError, match="No releases found at listing"):
        refresh.latest_year(system.runtime, "listing", r"year-(\d{4})")


def test_fetch_stores_a_new_source_and_describes_it(system, tmp_path):
    system.downloads["https://example.test/source.csv"] = b"content"
    source = refresh.fetch(system.runtime, "https://example.test/source.csv", tmp_path, False, 2025)
    record = source.record()
    assert source.path.read_bytes() == b"content"
    assert record.pop("source_modified_utc").endswith("+00:00")
    assert record == {"url": "https://example.test/source.csv", "bytes": 7, "release_year": 2025}


def test_fetch_keeps_the_cached_source_when_it_is_current(system, tmp_path):
    (tmp_path / "source.csv").write_bytes(b"cached")
    source = refresh.fetch(system.runtime, "https://example.test/source.csv", tmp_path, False)
    assert source.path.read_bytes() == b"cached"
    assert "--time-cond" in system.commands[0]


def test_offline_fetch_uses_no_network_and_rejects_a_missing_source(system, tmp_path):
    with pytest.raises(ValueError, match="Missing cached source"):
        refresh.fetch(system.runtime, "https://example.test/source.csv", tmp_path, True)
    assert system.commands == []


def test_a_busy_cache_is_reported(tmp_path):
    with refresh.locked_cache(tmp_path), pytest.raises(ValueError, match="Another command is using the downloads"):
        with refresh.locked_cache(tmp_path):
            pass


def station_days(system, archive, year=2025):
    return [
        (day["station_id"], day["observation_date"], day["tmax"], day["tmin"])
        for day in refresh.read_station_days(system.runtime, archive, year)
    ]


def test_station_days_have_the_extreme_valid_united_states_readings(system, tmp_path):
    archive = write_weather(
        tmp_path / "2025.csv.gz",
        "US000000001,20250101,TMAX,200,,,S,",
        "US000000001,20250101,TMAX,999,,X,S,",
        "US000000001,20250101,TMIN,-9999,,,S,",
        "US000000001,20250101,TOBS,-50,,,S,",
        "US000000001,20250101,PRCP,5,,,S,",
        "CA000000001,20250101,TMAX,220,,,S,",
    )
    assert station_days(system, archive) == [("US000000001", dt.date(2025, 1, 1), 200, -50)]


def test_a_date_that_occurs_twice_gives_partial_station_days(system, tmp_path):
    archive = write_weather(
        tmp_path / "2025.csv.gz",
        "US000000001,20250228,TMAX,200,,,S,",
        "US000000001,20250301,TMAX,210,,,S,",
        "US000000001,20250228,TMIN,20,,,S,",
    )
    first, second = dt.date(2025, 2, 28), dt.date(2025, 3, 1)
    assert station_days(system, archive) == [
        ("US000000001", first, 200, 200), ("US000000001", second, 210, 210), ("US000000001", first, 20, 20),
    ]


def test_a_reading_from_another_year_stops_the_load(system, tmp_path):
    archive = write_weather(tmp_path / "2025.csv.gz", "US000000001,20240101,TMAX,200,,,S,")
    with pytest.raises(subprocess.CalledProcessError):
        station_days(system, archive)


@pytest.mark.parametrize("damage", [lambda content: b"not a gzip archive", lambda content: content[:-4]])
def test_a_damaged_archive_stops_the_load(system, tmp_path, damage):
    archive = write_weather(tmp_path / "2025.csv.gz", "US000000001,20250101,TMAX,200,,,S,")
    archive.write_bytes(damage(archive.read_bytes()))
    with pytest.raises(subprocess.CalledProcessError):
        station_days(system, archive)


def test_refresh_loads_every_source_and_publishes_once(system, cached_sources, boundary_reads, capsys, caplog):
    refresh.refresh(system.runtime, refresh_options(cached_sources))
    database = system.database
    assert {model for model in database.loaded if isinstance(model, type)} == {
        model for _, _, model in refresh.SHAPES} | {Country}
    assert database.loaded[UsCounty] == "tl_2025_us_county.zip"
    assert database.loaded["stations"][0]["station_id"] == "US000000001"
    assert len(database.loaded[2025]) == 1
    ((tiger_year, sources),) = database.published
    assert tiger_year == 2025
    assert sources["2025.csv.gz"]["release_year"] == 2025
    assert "release_year" not in sources["ne_10m_admin_0_countries.zip"]
    # Standard output holds only the result, so other programs can read it.
    assert json.loads(capsys.readouterr().out)["observation_end"] == "2025-01-01"
    assert "Loading tl_2025_us_county.zip into us_counties" in caplog.messages
    assert "Loading daily temperatures for 2025" in caplog.messages


def test_refresh_uses_the_newest_releases_by_default(system, cached_sources, boundary_reads):
    system.pages[f"{refresh.NOAA}/by_year/"] = 'href="2025.csv.gz"'
    system.pages[f"{refresh.TIGER}/"] = 'href="TIGER2025/"'
    refresh.refresh(system.runtime, refresh_options(
        cached_sources, through_year=None, tiger_year=None, offline=False))
    assert system.database.published[0][0] == 2025


def test_refresh_that_omits_a_stored_year_stops_before_any_download(system, tmp_path):
    system.database.years = [2023, 2024, 2025]
    with pytest.raises(ValueError, match="would remove these stored weather years: 2023, 2024"):
        refresh.refresh(system.runtime, refresh_options(tmp_path, offline=False))
    assert not any(command[0] == "curl" for command in system.commands)
    assert system.database.published == []


def test_failure_after_publication_says_that_the_data_is_published(system, cached_sources, boundary_reads):
    system.failing_program = "vacuumdb"
    with pytest.raises(MapDatabaseError, match="The new data is published, but another step failed"):
        refresh.refresh(system.runtime, refresh_options(cached_sources))
    assert len(system.database.published) == 1


@pytest.mark.parametrize("pending", [[], ["baseline"]])
def test_prepare_always_reloads_a_running_tile_service(system, pending, caplog):
    system.database.pending = pending
    system.tile_service = "[::1]:7800"
    system.pages["http://[::1]:7800/index.json"] = "{}"
    refresh.main(system.runtime, ["prepare"])
    assert system.commands[-1][-2:] == ["--retry-all-errors", "http://[::1]:7800/index.json"]
    assert ("Applied migrations: baseline" in caplog.messages) == bool(pending)


def test_prepare_works_without_a_published_tile_service(system):
    refresh.main(system.runtime, ["prepare"])
    assert not any(command[0] == "curl" for command in system.commands)


def test_a_stopped_refresh_has_already_reloaded_the_tile_service(system, tmp_path):
    system.database.years = [2024]
    system.tile_service = "127.0.0.1:7800"
    system.pages["http://127.0.0.1:7800/index.json"] = "{}"
    with pytest.raises(ValueError, match="would remove"):
        refresh.refresh(system.runtime, refresh_options(tmp_path))
    assert system.commands[-1][-1] == "http://127.0.0.1:7800/index.json"


def test_a_failed_layer_reload_does_not_hide_the_loaded_data(system, cached_sources, boundary_reads, capsys):
    system.tile_service = "127.0.0.1:7800"
    system.failing_program = "http://127.0.0.1:7800/index.json"
    with pytest.raises(MapDatabaseError, match="The new data is published, but another step failed"):
        refresh.refresh(system.runtime, refresh_options(cached_sources))
    assert any("vacuumdb" in command for command in system.commands)
    copy = cached_sources / "zip.csv"
    copy.write_text(POSTAL_HEADER + "AREA,DISTRICT,1,601,ADJUNTAS,1 MAIN,ADJUNTAS,PR,601,98\n")
    with pytest.raises(MapDatabaseError, match="The ZIP codes are loaded, but"):
        refresh.main(system.runtime, ["postal", "--file", str(copy)])
    assert '"zip_locale_rows": 1' in capsys.readouterr().out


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
    assert system.commands == []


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


def test_the_default_configuration_reads_the_documented_tile_release(system, cached_sources, tmp_path):
    refresh.build_tiles(system.runtime, tile_options(cached_sources, tmp_path / "release"))
    expected = json.loads((tmp_path / "release" / "config.json").read_text())
    for archive in expected["data"].values():
        archive["mbtiles"] = f"src/tile-release/{archive['mbtiles']}"
    assert json.loads((refresh.DATA / "config.json").read_text()) == expected


def test_tile_release_rejects_an_unsupported_census_year(system, tmp_path):
    with pytest.raises(ValueError, match="TIGER year"):
        refresh.build_tiles(system.runtime, tile_options(tmp_path, tmp_path / "release", tiger_year=2027))
    assert system.commands == []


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
    (row,) = system.database.loaded["postal"]
    assert (row["delivery_zipcode"], row["physical_zip"], row["physical_zip4"]) == ("00501", "00501", "0012")
    assert row["area_code"] is None


def test_postal_codes_load_from_a_csv_copy_without_the_network(system, tmp_path):
    copy = tmp_path / "zip.csv"
    copy.write_text(POSTAL_HEADER + "AREA,DISTRICT,1,601,ADJUNTAS,1 MAIN,ADJUNTAS,PR,601,98.0\n")
    refresh.main(system.runtime, ["postal", "--file", str(copy)])
    (row,) = system.database.loaded["postal"]
    assert (row["delivery_zipcode"], row["physical_zip4"]) == ("00601", "0098")
    assert not any(command[0] in ("curl", "docker") for command in system.commands)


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
        (POSTAL_HEADER + "AREA,DISTRICT,1,00501\n", "Expected 10 fields on workbook row 2"),
        (POSTAL_HEADER + "AREA,DISTRICT,1,ABC,TOWN,1 MAIN,TOWN,NY,501,12\n", "Invalid delivery ZIP on workbook row 2"),
    ],
)
def test_invalid_postal_workbook_is_not_loaded(system, tmp_path, container_output, message):
    (tmp_path / "zip_locale_detail.xlsx").write_bytes(b"workbook")
    system.container_output = container_output
    with pytest.raises(ValueError, match=message):
        refresh.load_postal(system.runtime, postal_options(tmp_path))
    assert system.database.loaded == {}


def test_postal_source_must_be_official_and_linked(system, tmp_path):
    with pytest.raises(ValueError, match="official HTTPS"):
        refresh.load_postal(system.runtime, postal_options(tmp_path, url="https://example.test/a.xlsx"))
    system.pages[refresh.POSTALPRO] = "maintenance"
    with pytest.raises(ValueError, match="No ZIP Locale workbook"):
        refresh.load_postal(system.runtime, postal_options(tmp_path, url=None, offline=False))


def tax_file(tmp_path, *rows, header=",".join(refresh.TAX_COLUMNS)):
    path = tmp_path / "sales.csv"
    path.write_text("\ufeff" + "".join(f"{row}\n" for row in (header, *rows)))
    return path


def test_the_last_sales_tax_row_of_a_region_wins(system, tmp_path):
    tax_file(tmp_path, 'KS,00001,"Town, County",0.06,0.05,0.01,0,0,1', 'KS,00001,"Town, County",0.08,0.05,0.03,0,,1',
             "KS,00001,,0.07,0.05,0.02,0,0,")
    refresh.main(system.runtime, ["sales-tax", "--directory", str(tmp_path)])
    first, second = system.database.loaded["taxes"]
    assert (first["tax_region_name"], first["estimated_combined_rate"], first["estimated_special_rate"]) == (
        "Town, County", 0.08, None)
    assert (first["zipcode"], first["risk_level"]) == ("00001", 1)
    assert (second["tax_region_name"], second["risk_level"]) == (None, None)


@pytest.mark.parametrize(
    ("header", "row", "message"),
    [
        ("State,ZipCode", "", "Unexpected tax CSV header"),
        (",".join(refresh.TAX_COLUMNS), "KS,00001", "Expected 9 tax fields on line 2"),
        (",".join(refresh.TAX_COLUMNS), "KS,00001,Town,invalid,0,0,0,0,1", "could not convert string to float"),
    ],
)
def test_an_invalid_tax_file_is_not_loaded(system, tmp_path, header, row, message):
    tax_file(tmp_path, row, header=header)
    with pytest.raises(ValueError, match=message):
        refresh.main(system.runtime, ["sales-tax", "--directory", str(tmp_path)])
    assert system.database.loaded == {}


def test_tax_files_come_from_the_selected_data_directory(system, tmp_path, monkeypatch):
    directory = tmp_path / "src" / "TAXRATES_ZIP5"
    directory.mkdir(parents=True)
    tax_file(directory, "KS,00001,Town,0.06,0.05,0.01,0,0,1")
    monkeypatch.setenv("MOVING_MAP_DATA", str(tmp_path))
    refresh.main(system.runtime, ["sales-tax"])
    assert len(system.database.loaded["taxes"]) == 1


def test_a_directory_without_tax_files_is_reported(system, tmp_path):
    with pytest.raises(ValueError, match="No tax CSV files found"):
        refresh.main(system.runtime, ["sales-tax", "--directory", str(tmp_path)])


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
        refresh.geocoder_status(system.runtime, GeocoderStatusOptions("https://example.test"))


def test_status_command_reports_the_published_coverage(system, capsys):
    refresh.main(system.runtime, ["status"])
    assert json.loads(capsys.readouterr().out) == {"tiger_year": 2025, "observation_end": "2025-01-01"}


def test_status_command_reports_an_empty_map(system, caplog):
    system.database.status = None
    refresh.main(system.runtime, ["status"])
    assert caplog.messages == ["No map data is published. Run the refresh first."]


@pytest.mark.parametrize(
    "arguments",
    [["run", "--offline"], ["tiles", "--offline", "--output", "release"], ["postal", "--offline"],
     ["postal", "--file", "zip.csv", "--offline", "--url", POSTAL_URL]],
)
def test_incomplete_or_conflicting_options_stop_a_command(system, arguments):
    with pytest.raises(SystemExit):
        refresh.main(system.runtime, arguments)
    assert system.commands == []


def test_command_line_runs_each_loader(system, cached_sources, boundary_reads, tmp_path):
    cache = str(cached_sources)
    (cached_sources / "zip_locale_detail.xlsx").write_bytes(b"workbook")
    system.container_output = POSTAL_HEADER
    refresh.main(system.runtime, ["postal", "--offline", "--cache", cache, "--url", POSTAL_URL])
    refresh.main(system.runtime, ["tiles", "--offline", "--cache", cache, "--tiger-year", "2025",
                                  "--output", str(tmp_path / "release")])
    refresh.main(system.runtime, ["run", "--offline", "--cache", cache, "--from-year", "2025",
                                  "--through-year", "2025", "--tiger-year", "2025"])
    assert (tmp_path / "release" / "config.json").is_file()
    assert len(system.database.published) == 1
