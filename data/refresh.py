#!/usr/bin/env python3
"""Refresh Moving Map's PostGIS layers from NOAA and Census source releases."""

import argparse
import csv
import datetime as dt
import fcntl
import io
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from sqlalchemy.exc import SQLAlchemyError

from boundaries import GDAL, read_boundaries
from map_database.connection import published_address, read_connection_settings
from map_database.database import MapDatabase
from map_database.errors import MapDatabaseError
from map_database.models import (
    Country, ElementarySchoolDistrict, SecondarySchoolDistrict, UnifiedSchoolDistrict, UsCoastline, UsCounty, UsState,
    UsZipcode,
)
from scripts.parse_stations import read_stations
from tile_archive import has_tiles


DATA = Path(__file__).resolve().parent
COMPOSE = ["bash", str(DATA.parent / "images/compose.sh")]
NOAA = "https://www.ncei.noaa.gov/pub/data/ghcn/daily"
TIGER = "https://www2.census.gov/geo/tiger"
EARTH = "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip"
POSTALPRO = "https://postalpro.usps.com/ZIP_Locale_Detail"
OSM_REPLICATION = "https://download.geofabrik.de/north-america-updates"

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
TAX_COLUMNS = {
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

    run: Callable[..., subprocess.CompletedProcess]
    spawn: Callable[..., subprocess.Popen]
    today: Callable[[], dt.date]
    open_database: Callable[..., MapDatabase]


SYSTEM_RUNTIME = Runtime(
    run=subprocess.run, spawn=subprocess.Popen, today=dt.date.today, open_database=MapDatabase,
)


def curl(runtime, *args, **kwargs):
    return runtime.run(
        ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
         "--connect-timeout", "15", "--speed-limit", "4096", "--speed-time", "40", *args],
        check=True, **kwargs,
    )


def latest_year(runtime, url, pattern):
    listing = curl(runtime, url, capture_output=True, text=True).stdout
    years = [int(year) for year in re.findall(pattern, listing) if int(year) <= runtime.today().year]
    if not years:
        raise ValueError(f"No releases found at {url}")
    return max(years)


def fetch(runtime, url, cache, offline, release_year=None):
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
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing cached source {path}")
    modified = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC).isoformat()
    record = {"url": url, "bytes": path.stat().st_size, "source_modified_utc": modified}
    return path, record if release_year is None else {**record, "release_year": release_year}


@contextmanager
def locked_cache(cache):
    """Keep other commands from changing the downloads while this one uses them."""
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / ".refresh.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError(f"Another command is using the downloads in {cache}. Try again when it ends") from error
        yield


def tiger_url(year, code, region="us"):
    return f"{TIGER}/TIGER{year}/{code}/tl_{year}_{region}_{code.lower()}.zip"


def read_station_days(runtime, path, year):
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
            stations = {}
            for station_id, _, value in readings:
                stations.setdefault(station_id, []).append(int(value))
            for station_id, values in stations.items():
                yield {
                    "station_id": station_id, "observation_date": observation_date, "observation_year": year,
                    "tmax": max(values), "tmin": min(values),
                }


def connect(runtime):
    settings = read_connection_settings(runtime.run, COMPOSE)
    return settings, runtime.open_database(settings)


def reload_layers(runtime):
    """Make a running pg_tileserv read the current table shapes. It keeps the old ones in memory."""
    address = published_address(runtime.run, COMPOSE, LAYER_SERVICE, LAYER_PORT)
    if address:
        host, port = address
        host = f"[{host}]" if ":" in host else host
        # The service starts again after a database failure, and it refuses connections until then.
        curl(runtime, "--retry-connrefused", f"http://{host}:{port}/index.json", stdout=subprocess.DEVNULL)


def update_statistics(runtime, settings):
    """Give the query planner the statistics of the new rows."""
    runtime.run([
        *COMPOSE, "exec", "-T", "timescale", "vacuumdb", "--analyze", "--quiet",
        "--username", settings.user, "--dbname", settings.database,
    ], check=True)


class FollowUp:
    """Steps after a database change. A failed step must not hide that the change is complete."""

    def __init__(self):
        self.failures = []

    def attempt(self, step, *arguments):
        try:
            step(*arguments)
        except subprocess.CalledProcessError as error:
            self.failures.append(str(error))

    def report(self, change):
        if self.failures:
            raise MapDatabaseError(f"{change}, but another step failed: {'; '.join(self.failures)}")


@contextmanager
def open_loader(runtime, database, follow_up):
    """Prepare the database and reload the layers before the new data is loaded."""
    with database.open_loader() as loader:
        if loader.applied_migrations:
            print(f"Applied migrations: {', '.join(loader.applied_migrations)}")
        follow_up.attempt(reload_layers, runtime)
        yield loader


def prepare(runtime):
    _, database = connect(runtime)
    applied_migrations = database.prepare()
    if applied_migrations:
        print(f"Applied migrations: {', '.join(applied_migrations)}")
    follow_up = FollowUp()
    # An interrupted command can leave the layers of the tile service outdated, so always reload them.
    follow_up.attempt(reload_layers, runtime)
    follow_up.report("The map database is ready")
    print("The map database is ready.")


def refresh(runtime, args):
    cache = args.cache.resolve()
    with locked_cache(cache):
        sources = {}

        def source(url, release_year=None):
            path, record = fetch(runtime, url, cache, args.offline, release_year)
            sources[path.name] = record
            return path

        last_year = args.through_year or latest_year(runtime, f"{NOAA}/by_year/", r'href="(\d{4})\.csv\.gz"')
        tiger_year = args.tiger_year or latest_year(runtime, f"{TIGER}/", r'href="TIGER(\d{4})/"')
        if not 1763 <= args.from_year <= last_year <= runtime.today().year:
            raise ValueError("Weather years must be an ascending range from 1763 to the current year")
        if not 2007 <= tiger_year <= runtime.today().year:
            raise ValueError("TIGER year is outside the supported release years")
        weather_years = range(args.from_year, last_year + 1)

        settings, database = connect(runtime)
        follow_up = FollowUp()
        with open_loader(runtime, database, follow_up) as loader:
            omitted = [str(year) for year in loader.stored_years() if year not in weather_years]
            if omitted:
                raise ValueError(f"The refresh would remove these stored weather years: {', '.join(omitted)}")

            stations = source(f"{NOAA}/ghcnd-stations.txt")
            weather = {year: source(f"{NOAA}/by_year/{year}.csv.gz", year) for year in weather_years}
            shapes = [
                (source(tiger_url(tiger_year, code, region), tiger_year), model) for code, region, model in SHAPES
            ]
            shapes.append((source(EARTH), Country))

            for path, model in shapes:
                print(f"Loading {path.name} into {model.__table__.name}", flush=True)
                loader.stage_boundary(model, read_boundaries(runtime, path, model))
            loader.stage_stations(read_stations(stations))
            for year, path in weather.items():
                print(f"Loading daily temperatures for {year}", flush=True)
                loader.stage_readings(year, read_station_days(runtime, path, year))
            print("Publishing the map data", flush=True)
            loader.publish(tiger_year, sources)
        follow_up.attempt(update_statistics, runtime, settings)
        show_status(database)
        follow_up.report("The new data is published")


def build_tile(runtime, path, bundle, name, layer, zoom):
    filename = f"{name}.mbtiles"
    print(f"Building {filename} from {path.name}", flush=True)
    runtime.run([
        "docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
        "--mount", f"type=bind,source={path.parent},target=/inputs,readonly",
        "--mount", f"type=bind,source={bundle},target=/output",
        GDAL, "ogr2ogr", "-f", "MBTiles", f"/output/{filename}",
        f"/vsizip//inputs/{path.name}/{path.stem}.shp",
        "-t_srs", "EPSG:3857", "-nln", layer, "-dsco", f"MAXZOOM={zoom}",
        "-dsco", f"DESCRIPTION=Moving Map, {path.stem}", "--config", "GDAL_NUM_THREADS", "3",
    ], check=True)


def publish_tiles(bundle, output, sources):
    config = {"data": {}, "options": {"paths": {"root": "/data", "fonts": "/fonts"}, "serveAllFonts": True}}
    for name in sources:
        filename = f"{name}.mbtiles"
        if not has_tiles(bundle / filename):
            raise ValueError(f"No vector tiles in {filename}")
        config["data"][name] = {"mbtiles": filename}
    (bundle / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    (bundle / "sources.json").write_text(json.dumps(sources, indent=2) + "\n")
    bundle.replace(output)
    print(f"Published {len(sources)} tile archives in {output}")


def build_tiles(runtime, args):
    cache = args.cache.resolve()
    output = args.output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError(f"Choose a new directory for the tile release: {output}")
    tiger_year = args.tiger_year or latest_year(runtime, f"{TIGER}/", r'href="TIGER(\d{4})/"')
    output.parent.mkdir(parents=True, exist_ok=True)
    with locked_cache(cache), tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle = Path(tmp) / "bundle"
        bundle.mkdir()
        sources = {}
        for name, category, layer, zoom in TILESETS:
            url = tiger_url(tiger_year, category) if category else EARTH
            path, sources[name] = fetch(runtime, url, cache, args.offline, tiger_year if category else None)
            build_tile(runtime, path, bundle, name, layer, zoom)
        publish_tiles(bundle, output, sources)


def read_postal_codes(lines):
    """Yield one record for each row of the ZIP Locale sheet and restore the leading zeros."""
    rows = csv.DictReader(lines)
    # PostalPro's current workbook has the area name without an area code column.
    missing = POSTAL_COLUMNS.keys() - {"AREA CODE"} - set(rows.fieldnames or [])
    if missing:
        raise ValueError(f"Missing PostalPro fields: {', '.join(sorted(missing))}")
    for number, row in enumerate(rows, 2):
        if None in row or None in row.values():
            raise ValueError(f"Expected {len(rows.fieldnames)} fields on workbook row {number}")
        for name, width in POSTAL_WIDTHS.items():
            # Spreadsheets can store a code as a decimal number.
            value = row[name].strip().removesuffix(".0")
            row[name] = value.zfill(width) if value.isdigit() else value
        if not re.fullmatch(r"\d{5}", row["DELIVERY ZIPCODE"]):
            raise ValueError(f"Invalid delivery ZIP on workbook row {number}")
        yield {column: row.get(name) or None for name, column in POSTAL_COLUMNS.items()}


def postal_workbook(runtime, args, cache):
    """Return the rows of the official workbook as CSV text, with its source record."""
    url = args.url
    if not url:
        listing = curl(runtime, POSTALPRO, capture_output=True, text=True).stdout
        match = re.search(r'href="([^"]+/zip_locale_detail\.xlsx)"', listing, re.I)
        if not match:
            raise ValueError(f"No ZIP Locale workbook linked from {POSTALPRO}")
        url = urljoin(POSTALPRO, match[1])
    if urlparse(url).netloc != "postalpro.usps.com" or not url.startswith("https://"):
        raise ValueError("Use the official HTTPS PostalPro workbook URL")
    path, source = fetch(runtime, url, cache, args.offline)
    converted = runtime.run([
        "docker", "run", "--rm", "--network", "none",
        "--mount", f"type=bind,source={cache},target=/inputs,readonly",
        GDAL, "ogr2ogr", "-f", "CSV", "/vsistdout/", f"/inputs/{path.name}", "ZIP_Locale",
        "-oo", "HEADERS=FORCE", "-oo", "FIELD_TYPES=STRING",
    ], check=True, capture_output=True, text=True)
    return converted.stdout, source


def load_postal(runtime, args):
    if args.file:
        content, source = args.file.read_text(encoding="utf-8-sig"), {"file": str(args.file)}
    else:
        cache = args.cache.resolve()
        with locked_cache(cache):
            content, source = postal_workbook(runtime, args, cache)
    records = list(read_postal_codes(io.StringIO(content, newline="")))
    _, database = connect(runtime)
    follow_up = FollowUp()
    with open_loader(runtime, database, follow_up) as loader:
        count = loader.replace_postal_codes(records)
    print(json.dumps({**source, "zip_locale_rows": count}, indent=2))
    follow_up.report("The ZIP codes are loaded")


def read_sales_taxes(paths):
    """Return one record for each ZIP code and tax region. The last file row wins."""
    records = {}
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


def load_sales_taxes(runtime, args):
    paths = sorted(args.directory.glob("*.csv"))
    if not paths:
        raise ValueError(f"No tax CSV files found in {args.directory}")
    records = read_sales_taxes(paths)
    _, database = connect(runtime)
    follow_up = FollowUp()
    with open_loader(runtime, database, follow_up) as loader:
        count = loader.replace_sales_taxes(records)
    print(json.dumps({"files": len(paths), "sales_tax_rows": count}, indent=2))
    follow_up.report("The sales taxes are loaded")


def show_status(database):
    status = database.read_status()
    if status is None:
        print("No map data is published. Run the refresh first.")
    else:
        print(json.dumps(status, indent=2, default=str))


def geocoder_status(runtime, replication_url):
    response = runtime.run(
        [*COMPOSE, "exec", "-T", "nominatim", "curl", "-fsS",
         "http://127.0.0.1:8080/status?format=json"], check=True, capture_output=True, text=True,
    )
    status = json.loads(response.stdout)
    if status.get("status") != 0:
        raise ValueError(f"Nominatim reported {status.get('message', 'an error')}")
    source = curl(runtime, replication_url.rstrip("/") + "/state.txt", capture_output=True, text=True).stdout
    upstream = next((line.partition("=")[2].replace("\\:", ":")
                     for line in source.splitlines() if line.startswith("timestamp=")), None)
    if upstream is None:
        raise ValueError("The OSM replication server returned no update timestamp")
    print(json.dumps({"geocoder_data_updated": status["data_updated"], "upstream_through": upstream}, indent=2))


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="create or update the tables of the map database")
    load = commands.add_parser("run", help="fetch, load, validate and publish map data")
    load.add_argument("--cache", type=Path, default=DATA / "src/refresh-cache")
    load.add_argument("--from-year", type=int, default=2014)
    load.add_argument("--through-year", type=int)
    load.add_argument("--tiger-year", type=int)
    load.add_argument("--offline", action="store_true", help="use files already in the cache")
    tiles = commands.add_parser("tiles", help="build a versioned bundle for TileServer GL")
    tiles.add_argument("--cache", type=Path, default=DATA / "src/refresh-cache")
    tiles.add_argument("--tiger-year", type=int)
    tiles.add_argument("--offline", action="store_true")
    tiles.add_argument("--output", type=Path, required=True)
    postal = commands.add_parser("postal", help="load the current PostalPro ZIP Locale workbook")
    postal.add_argument("--cache", type=Path, default=DATA / "src/refresh-cache")
    postal.add_argument("--url", help="use a recorded PostalPro workbook URL")
    postal.add_argument("--offline", action="store_true")
    postal.add_argument("--file", type=Path, help="load a CSV copy of the workbook, such as data/us_zip_codes.csv")
    taxes = commands.add_parser("sales-tax", help="load the Avalara ZIP code CSV files")
    source_data = Path(os.environ.get("MOVING_MAP_DATA", DATA))
    taxes.add_argument("--directory", type=Path, default=source_data / "src/TAXRATES_ZIP5")
    commands.add_parser("status", help="report the active data's coverage")
    geocoder = commands.add_parser("geocoder-status", help="compare the geocoder with its OSM feed")
    geocoder.add_argument("--replication-url", default=OSM_REPLICATION)
    args = parser.parse_args(arguments)
    if args.command == "run" and args.offline and (args.through_year is None or args.tiger_year is None):
        parser.error("--offline requires --through-year and --tiger-year")
    if args.command == "tiles" and args.offline and args.tiger_year is None:
        parser.error("tiles --offline requires --tiger-year")
    if args.command == "postal" and args.offline and not args.url:
        parser.error("postal --offline requires --url")
    if args.command == "postal" and args.file and (args.url or args.offline):
        parser.error("postal --file cannot be used with --url or --offline")
    return args


def main(runtime, arguments):
    args = parse_arguments(arguments)
    commands = {
        "prepare": lambda: prepare(runtime),
        "run": lambda: refresh(runtime, args),
        "tiles": lambda: build_tiles(runtime, args),
        "postal": lambda: load_postal(runtime, args),
        "sales-tax": lambda: load_sales_taxes(runtime, args),
        "status": lambda: show_status(connect(runtime)[1]),
        "geocoder-status": lambda: geocoder_status(runtime, args.replication_url),
    }
    commands[args.command]()


if __name__ == "__main__":
    try:
        main(SYSTEM_RUNTIME, sys.argv[1:])
    except (ValueError, OSError, subprocess.CalledProcessError, MapDatabaseError, SQLAlchemyError) as error:
        print(f"{Path(sys.argv[0]).name} failed: {error}", file=sys.stderr)
        sys.exit(1)
