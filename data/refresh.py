#!/usr/bin/env python3
"""Refresh Moving Map's PostGIS layers from NOAA and Census source releases."""

import csv
import datetime as dt
import fcntl
import io
import itertools
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from sqlalchemy.exc import SQLAlchemyError

from boundaries import GDAL, read_boundaries
from command_options import (
    DATA, GeocoderStatusOptions, PostalOptions, PrepareOptions, RefreshOptions, SalesTaxOptions, StatusOptions,
    TileOptions, parse_arguments,
)
from map_database.connection import ConnectionSettings, published_address, read_connection_settings
from map_database.database import MapDatabase
from map_database.errors import MapDatabaseError
from map_database.loading import MapLoader, Record, StationDay
from map_database.models import (
    Base, Country, ElementarySchoolDistrict, SecondarySchoolDistrict, UnifiedSchoolDistrict, UsCoastline, UsCounty,
    UsState, UsZipcode,
)
from releases import TIGER, Source, SourceRecord, TigerRelease, WeatherYears
from scripts.parse_stations import read_stations
from tile_archive import has_tiles

LOGGER = logging.getLogger("moving_map.refresh")

COMPOSE = ["bash", str(DATA.parent / "images/compose.sh")]
NOAA = "https://www.ncei.noaa.gov/pub/data/ghcn/daily"
EARTH = "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip"
POSTALPRO = "https://postalpro.usps.com/ZIP_Locale_Detail"

SHAPES = (
    ("COUNTY", "us", UsCounty),
    ("STATE", "us", UsState),
    ("ZCTA520", "us", UsZipcode),
    ("COASTLINE", "us", UsCoastline),
    ("ELSD", "06", ElementarySchoolDistrict),
    ("SCSD", "06", SecondarySchoolDistrict),
    ("UNSD", "06", UnifiedSchoolDistrict),
)

# The map database layers that pg_tileserv serves.
LAYER_SERVICE = "pg_tileserv"
LAYER_PORT = 7800

POSTAL_COLUMNS = {
    "AREA NAME": "area_name", "AREA CODE": "area_code", "DISTRICT NAME": "district_name",
    "DISTRICT NO": "district_no", "DELIVERY ZIPCODE": "delivery_zipcode", "LOCALE NAME": "locale_name",
    "PHYSICAL DELV ADDR": "physical_delv_addr", "PHYSICAL CITY": "physical_city",
    "PHYSICAL STATE": "physical_state", "PHYSICAL ZIP": "physical_zip", "PHYSICAL ZIP 4": "physical_zip4",
}
POSTAL_WIDTHS = {"DELIVERY ZIPCODE": 5, "PHYSICAL ZIP": 5, "PHYSICAL ZIP 4": 4}

# Each Avalara field, its column, and its type.
TAX_COLUMNS: dict[str, tuple[str, Callable[[str], object]]] = {
    "State": ("state", str), "ZipCode": ("zipcode", str), "TaxRegionName": ("tax_region_name", str),
    "EstimatedCombinedRate": ("estimated_combined_rate", float), "StateRate": ("state_rate", float),
    "EstimatedCountyRate": ("estimated_county_rate", float), "EstimatedCityRate": ("estimated_city_rate", float),
    "EstimatedSpecialRate": ("estimated_special_rate", float), "RiskLevel": ("risk_level", int),
}

# Tile archive name, Census source, vector layer ID, and maximum zoom.
TILESETS = (
    ("us-counties", "COUNTY", "us_counties", 12),
    ("us-states", "STATE", "us_states", 12),
    ("us-zip-codes", "ZCTA520", "us_zipcodes", 11),
    ("us-coastline", "COASTLINE", "us_coastline", 11),
    ("countries", None, "countries", 5),
    ("us-border", "INTERNATIONALBOUNDARY", "us_border", 12),
)


@dataclass(frozen=True)
class Runtime:
    """The process, clock, and database access that the refresh commands need."""

    run: Callable[..., subprocess.CompletedProcess[Any]]
    spawn: Callable[..., subprocess.Popen[bytes]]
    today: Callable[[], dt.date]
    open_database: Callable[[ConnectionSettings], MapDatabase]


SYSTEM_RUNTIME = Runtime(
    run=subprocess.run, spawn=subprocess.Popen, today=dt.date.today, open_database=MapDatabase,
)


def show_result(result: Mapping[str, object]) -> None:
    """Write the result of a command to standard output. Progress messages go to the log."""
    print(json.dumps(result, indent=2, default=str))


def curl(runtime: Runtime, *args: str, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    return runtime.run(
        ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
         "--connect-timeout", "15", "--speed-limit", "4096", "--speed-time", "40", *args],
        check=True, **kwargs,
    )


def latest_year(runtime: Runtime, url: str, pattern: str) -> int:
    listing = curl(runtime, url, capture_output=True, text=True).stdout
    years = [int(year) for year in re.findall(pattern, listing) if int(year) <= runtime.today().year]
    if not years:
        raise ValueError(f"No releases found at {url}")
    return max(years)


def newest_tiger_release(runtime: Runtime, tiger_year: int | None) -> TigerRelease:
    """Return the release of the given year, or the newest one when no year is given."""
    year = latest_year(runtime, f"{TIGER}/", r'href="TIGER(\d{4})/"') if tiger_year is None else tiger_year
    return TigerRelease(year, runtime.today())


def fetch(runtime: Runtime, url: str, cache: Path, offline: bool, release_year: int | None = None) -> Source:
    path = cache / url.rsplit("/", 1)[-1]
    if not offline:
        partial = path.with_suffix(path.suffix + ".partial")
        partial.unlink(missing_ok=True)
        try:
            conditional = ["--time-cond", str(path)] if path.is_file() else []
            curl(runtime, *conditional, "--remote-time", "--output", str(partial), url)
            if partial.is_file():
                partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
    return Source(path, url, release_year)


@contextmanager
def locked_cache(cache: Path) -> Iterator[None]:
    """Keep other commands from changing the downloads while this one uses them."""
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / ".refresh.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError(f"Another command is using the downloads in {cache}. Try again when it ends") from error
        yield


def read_station_days(runtime: Runtime, path: Path, year: int) -> Iterator[StationDay]:
    """Yield the warmest and coldest readings of each station and date.

    A date can occur in several places of an archive, so the same station day can occur more than once.
    """
    with tempfile.TemporaryFile() as filtered:
        with runtime.spawn(["gzip", "-dc", "--", str(path)], stdout=subprocess.PIPE) as archive:
            runtime.run(
                ["awk", "-F,", "-v", f"year={year}", """
                    $1 ~ /^US/ && $3 ~ /^(TMIN|TMAX|TOBS|TAVG)$/ && $6 == "" && $4 != -9999 {
                        if (NF != 8 || length($1) != 11 || length($2) != 8 ||
                            substr($2, 1, 4) != year || $4 !~ /^-?[0-9]+$/) exit 1
                        print $1 "," $2 "," $4
                    }
                """],
                stdin=archive.stdout, stdout=filtered, check=True,
            )
            archive.stdout.close()
            if archive.wait():
                raise subprocess.CalledProcessError(archive.returncode, archive.args)
        filtered.seek(0)
        records = (line.rstrip().split(",") for line in io.TextIOWrapper(filtered, "ascii"))
        for date_text, readings in itertools.groupby(records, key=lambda record: record[1]):
            observation_date = dt.date(int(date_text[:4]), int(date_text[4:6]), int(date_text[6:]))
            stations: dict[str, list[int]] = {}
            for station_id, _, value in readings:
                stations.setdefault(station_id, []).append(int(value))
            for station_id, values in stations.items():
                yield {
                    "station_id": station_id, "observation_date": observation_date, "observation_year": year,
                    "tmax": max(values), "tmin": min(values),
                }


def connect(runtime: Runtime) -> tuple[ConnectionSettings, MapDatabase]:
    settings = read_connection_settings(runtime.run, COMPOSE)
    return settings, runtime.open_database(settings)


def reload_layers(runtime: Runtime) -> None:
    """Make a running pg_tileserv read the current table shapes. It keeps the old ones in memory."""
    address = published_address(runtime.run, COMPOSE, LAYER_SERVICE, LAYER_PORT)
    if address:
        host, port = address
        host = f"[{host}]" if ":" in host else host
        # A starting service can reset the connection until it has read the database.
        curl(runtime, "--retry-all-errors", f"http://{host}:{port}/index.json", stdout=subprocess.DEVNULL)


def update_statistics(runtime: Runtime, settings: ConnectionSettings) -> None:
    """Give the query planner the statistics of the new rows."""
    runtime.run([
        *COMPOSE, "exec", "-T", "timescale", "vacuumdb", "--analyze", "--quiet",
        "--username", settings.user, "--dbname", settings.database,
    ], check=True)


class FollowUp:
    """Steps after a database change. A failed step must not hide that the change is complete."""

    def __init__(self) -> None:
        self.failures: list[str] = []

    def attempt(self, step: Callable[..., None], *arguments: object) -> None:
        try:
            step(*arguments)
        except subprocess.CalledProcessError as error:
            self.failures.append(str(error))

    def report(self, change: str) -> None:
        if self.failures:
            raise MapDatabaseError(f"{change}, but another step failed: {'; '.join(self.failures)}")


def log_migrations(applied_migrations: Sequence[str]) -> None:
    if applied_migrations:
        LOGGER.info("Applied migrations: %s", ", ".join(applied_migrations))


@contextmanager
def open_loader(runtime: Runtime, database: MapDatabase, follow_up: FollowUp) -> Iterator[MapLoader]:
    """Prepare the database and reload the layers before the new data is loaded."""
    with database.open_loader() as loader:
        log_migrations(loader.applied_migrations)
        follow_up.attempt(reload_layers, runtime)
        yield loader


def prepare(runtime: Runtime) -> None:
    _, database = connect(runtime)
    log_migrations(database.prepare())
    follow_up = FollowUp()
    # An interrupted command can leave the layers of the tile service outdated, so always reload them.
    follow_up.attempt(reload_layers, runtime)
    follow_up.report("The map database is ready")
    LOGGER.info("The map database is ready.")


def refresh(runtime: Runtime, options: RefreshOptions) -> None:
    cache = options.cache.resolve()
    with locked_cache(cache):
        sources: dict[str, SourceRecord] = {}

        def source(url: str, release_year: int | None = None) -> Path:
            downloaded = fetch(runtime, url, cache, options.offline, release_year)
            sources[downloaded.path.name] = downloaded.record()
            return downloaded.path

        last_year = options.through_year
        if last_year is None:
            last_year = latest_year(runtime, f"{NOAA}/by_year/", r'href="(\d{4})\.csv\.gz"')
        weather_years = WeatherYears(options.from_year, last_year, runtime.today())
        tiger_release = newest_tiger_release(runtime, options.tiger_year)

        settings, database = connect(runtime)
        follow_up = FollowUp()
        with open_loader(runtime, database, follow_up) as loader:
            omitted = [str(year) for year in loader.stored_years() if year not in weather_years]
            if omitted:
                raise ValueError(f"The refresh would remove these stored weather years: {', '.join(omitted)}")

            stations = source(f"{NOAA}/ghcnd-stations.txt")
            weather = {year: source(f"{NOAA}/by_year/{year}.csv.gz", year) for year in weather_years}
            shapes: list[tuple[Path, type[Base]]] = [
                (source(tiger_release.url(category, region), tiger_release.year), model)
                for category, region, model in SHAPES
            ]
            shapes.append((source(EARTH), Country))

            for path, model in shapes:
                LOGGER.info("Loading %s into %s", path.name, model.__table__.name)
                loader.stage_boundary(model, read_boundaries(runtime, path, model))
            loader.stage_stations(read_stations(stations))
            for year, path in weather.items():
                LOGGER.info("Loading daily temperatures for %s", year)
                loader.stage_readings(year, read_station_days(runtime, path, year))
            LOGGER.info("Publishing the map data")
            loader.publish(tiger_release.year, sources)
        follow_up.attempt(update_statistics, runtime, settings)
        show_status(database)
        follow_up.report("The new data is published")


def build_tile(runtime: Runtime, path: Path, bundle: Path, name: str, layer: str, zoom: int) -> None:
    filename = f"{name}.mbtiles"
    LOGGER.info("Building %s from %s", filename, path.name)
    runtime.run([
        "docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
        "--mount", f"type=bind,source={path.parent},target=/inputs,readonly",
        "--mount", f"type=bind,source={bundle},target=/output",
        GDAL, "ogr2ogr", "-f", "MBTiles", f"/output/{filename}",
        f"/vsizip//inputs/{path.name}/{path.stem}.shp",
        "-t_srs", "EPSG:3857", "-nln", layer, "-dsco", f"MAXZOOM={zoom}",
        "-dsco", f"DESCRIPTION=Moving Map, {path.stem}", "--config", "GDAL_NUM_THREADS", "3",
    ], check=True)


def publish_tiles(bundle: Path, output: Path, sources: Mapping[str, SourceRecord]) -> None:
    archives = {}
    for name in sources:
        filename = f"{name}.mbtiles"
        if not has_tiles(bundle / filename):
            raise ValueError(f"No vector tiles in {filename}")
        archives[name] = {"mbtiles": filename}
    config = {"data": archives, "options": {"paths": {"root": "/data", "fonts": "/fonts"}, "serveAllFonts": True}}
    (bundle / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    (bundle / "sources.json").write_text(json.dumps(sources, indent=2) + "\n")
    bundle.replace(output)
    LOGGER.info("Published %s tile archives in %s", len(sources), output)


def build_tiles(runtime: Runtime, options: TileOptions) -> None:
    cache = options.cache.resolve()
    output = options.output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError(f"Choose a new directory for the tile release: {output}")
    tiger_release = newest_tiger_release(runtime, options.tiger_year)
    output.parent.mkdir(parents=True, exist_ok=True)
    with locked_cache(cache), tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle = Path(tmp) / "bundle"
        bundle.mkdir()
        sources = {}
        for name, category, layer, zoom in TILESETS:
            if category:
                source = fetch(runtime, tiger_release.url(category), cache, options.offline, tiger_release.year)
            else:
                source = fetch(runtime, EARTH, cache, options.offline)
            sources[name] = source.record()
            build_tile(runtime, source.path, bundle, name, layer, zoom)
        publish_tiles(bundle, output, sources)


def read_postal_codes(lines: Iterable[str]) -> Iterator[Record]:
    """Yield one record for each row of the ZIP Locale sheet and restore the leading zeros."""
    rows = csv.DictReader(lines)
    # PostalPro's current workbook has the area name without an area code column.
    fields = rows.fieldnames or []
    missing = POSTAL_COLUMNS.keys() - {"AREA CODE"} - set(fields)
    if missing:
        raise ValueError(f"Missing PostalPro fields: {', '.join(sorted(missing))}")
    for number, row in enumerate(rows, 2):
        if None in row or None in row.values():
            raise ValueError(f"Expected {len(fields)} fields on workbook row {number}")
        for name, width in POSTAL_WIDTHS.items():
            # Spreadsheets can store a code as a decimal number.
            value = row[name].strip().removesuffix(".0")
            row[name] = value.zfill(width) if value.isdigit() else value
        if not re.fullmatch(r"\d{5}", row["DELIVERY ZIPCODE"]):
            raise ValueError(f"Invalid delivery ZIP on workbook row {number}")
        yield {column: row.get(name) or None for name, column in POSTAL_COLUMNS.items()}


def postal_workbook(runtime: Runtime, options: PostalOptions, cache: Path) -> tuple[str, SourceRecord]:
    """Return the rows of the official workbook as CSV text, with its source record."""
    url = options.url
    if not url:
        listing = curl(runtime, POSTALPRO, capture_output=True, text=True).stdout
        match = re.search(r'href="([^"]+/zip_locale_detail\.xlsx)"', listing, re.I)
        if not match:
            raise ValueError(f"No ZIP Locale workbook linked from {POSTALPRO}")
        url = urljoin(POSTALPRO, match[1])
    if urlparse(url).netloc != "postalpro.usps.com" or not url.startswith("https://"):
        raise ValueError("Use the official HTTPS PostalPro workbook URL")
    source = fetch(runtime, url, cache, options.offline)
    converted = runtime.run([
        "docker", "run", "--rm", "--network", "none",
        "--mount", f"type=bind,source={cache},target=/inputs,readonly",
        GDAL, "ogr2ogr", "-f", "CSV", "/vsistdout/", f"/inputs/{source.path.name}", "ZIP_Locale",
        "-oo", "HEADERS=FORCE", "-oo", "FIELD_TYPES=STRING",
    ], check=True, capture_output=True, text=True)
    return converted.stdout, source.record()


def load_postal(runtime: Runtime, options: PostalOptions) -> None:
    source: SourceRecord
    if options.file:
        content, source = options.file.read_text(encoding="utf-8-sig"), {"file": str(options.file)}
    else:
        cache = options.cache.resolve()
        with locked_cache(cache):
            content, source = postal_workbook(runtime, options, cache)
    records = list(read_postal_codes(io.StringIO(content, newline="")))
    _, database = connect(runtime)
    follow_up = FollowUp()
    with open_loader(runtime, database, follow_up) as loader:
        count = loader.replace_postal_codes(records)
    show_result({**source, "zip_locale_rows": count})
    follow_up.report("The ZIP codes are loaded")


def read_sales_taxes(paths: Iterable[Path]) -> list[Record]:
    """Return one record for each ZIP code and tax region. The last file row wins."""
    records: dict[tuple[object, object], Record] = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as lines:
            rows = csv.reader(lines)
            if next(rows, None) != list(TAX_COLUMNS):
                raise ValueError(f"Unexpected tax CSV header in {path}")
            for row in rows:
                if len(row) != len(TAX_COLUMNS):
                    raise ValueError(f"Expected {len(TAX_COLUMNS)} tax fields on line {rows.line_num} of {path}")
                record = {
                    column: convert(value) if value else None
                    for value, (column, convert) in zip(row, TAX_COLUMNS.values())
                }
                records[record["zipcode"], record["tax_region_name"]] = record
    return list(records.values())


def load_sales_taxes(runtime: Runtime, options: SalesTaxOptions) -> None:
    paths = sorted(options.directory.glob("*.csv"))
    if not paths:
        raise ValueError(f"No tax CSV files found in {options.directory}")
    records = read_sales_taxes(paths)
    _, database = connect(runtime)
    follow_up = FollowUp()
    with open_loader(runtime, database, follow_up) as loader:
        count = loader.replace_sales_taxes(records)
    show_result({"files": len(paths), "sales_tax_rows": count})
    follow_up.report("The sales taxes are loaded")


def show_status(database: MapDatabase) -> None:
    status = database.read_status()
    if status is None:
        LOGGER.warning("No map data is published. Run the refresh first.")
    else:
        show_result(status)


def geocoder_status(runtime: Runtime, options: GeocoderStatusOptions) -> None:
    response = runtime.run(
        [*COMPOSE, "exec", "-T", "nominatim", "curl", "-fsS",
         "http://127.0.0.1:8080/status?format=json"], check=True, capture_output=True, text=True,
    )
    status = json.loads(response.stdout)
    if status.get("status") != 0:
        raise ValueError(f"Nominatim reported {status.get('message', 'an error')}")
    source = curl(runtime, options.replication_url.rstrip("/") + "/state.txt", capture_output=True, text=True).stdout
    upstream = next((line.partition("=")[2].replace("\\:", ":")
                     for line in source.splitlines() if line.startswith("timestamp=")), None)
    if upstream is None:
        raise ValueError("The OSM replication server returned no update timestamp")
    show_result({"geocoder_data_updated": status["data_updated"], "upstream_through": upstream})


def main(runtime: Runtime, arguments: Sequence[str]) -> None:
    match parse_arguments(__doc__, arguments):
        case PrepareOptions():
            prepare(runtime)
        case RefreshOptions() as options:
            refresh(runtime, options)
        case TileOptions() as options:
            build_tiles(runtime, options)
        case PostalOptions() as options:
            load_postal(runtime, options)
        case SalesTaxOptions() as options:
            load_sales_taxes(runtime, options)
        case StatusOptions():
            show_status(connect(runtime)[1])
        case GeocoderStatusOptions() as options:
            geocoder_status(runtime, options)


def configure_logging() -> None:
    """Write the progress of the commands to standard error, with only the warnings of the libraries."""
    logging.basicConfig(format="%(message)s")
    logging.getLogger("moving_map").setLevel(logging.INFO)


if __name__ == "__main__":
    configure_logging()
    try:
        main(SYSTEM_RUNTIME, sys.argv[1:])
    except (ValueError, OSError, subprocess.CalledProcessError, MapDatabaseError, SQLAlchemyError) as error:
        LOGGER.error("%s failed: %s", Path(sys.argv[0]).name, error)
        sys.exit(1)
