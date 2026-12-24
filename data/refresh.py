#!/usr/bin/env python3
"""Refresh Moving Map's PostGIS layers from NOAA and Census source releases."""

import argparse
import csv
import datetime as dt
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from scripts.parse_stations import parse_stations_file


DATA = Path(__file__).resolve().parent
COMPOSE = ["bash", str(DATA.parent / "images/compose.sh")]
PSQL = [*COMPOSE, "exec", "-T", "timescale", "sh", "-c",
        'exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"', "psql"]
GDAL = "ghcr.io/osgeo/gdal:ubuntu-small-3.13.3"
NOAA = "https://www.ncei.noaa.gov/pub/data/ghcn/daily"
TIGER = "https://www2.census.gov/geo/tiger"
EARTH = "https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip"
POSTALPRO = "https://postalpro.usps.com/ZIP_Locale_Detail"
OSM_REPLICATION = "https://download.geofabrik.de/north-america-updates"

SHAPES = (
    ("COUNTY", "us", "us_counties"),
    ("STATE", "us", "us_states"),
    ("ZCTA520", "us", "us_zipcodes"),
    ("COASTLINE", "us", "us_coastline"),
    ("ELSD", "06", "us_ca_elementary_school_districts"),
    ("SCSD", "06", "us_ca_secondary_school_districts"),
    ("UNSD", "06", "us_ca_unified_school_districts"),
)

# Keep the existing vector layer IDs for clients of the TileServer endpoints.
TILESETS = (
    ("us-counties", "COUNTY", "tl_2023_us_county", 12),
    ("us-states", "STATE", "tl_2023_us_state", 12),
    ("us-zip-codes", "ZCTA520", "tl_2023_us_zcta520", 11),
    ("us-coastline", "COASTLINE", "tl_2023_us_coastline", 11),
    ("countries", None, "ne_10m_admin_0_countries", 5),
    ("us-border", "INTERNATIONALBOUNDARY", "tl_2023_us_border", 12),
)


@dataclass(frozen=True)
class Runtime:
    """The process and clock access that the refresh commands need."""

    run: Callable[..., subprocess.CompletedProcess]
    spawn: Callable[..., subprocess.Popen]
    today: Callable[[], dt.date]


SYSTEM_RUNTIME = Runtime(run=subprocess.run, spawn=subprocess.Popen, today=dt.date.today)


def psql(runtime, *args, **kwargs):
    return runtime.run([*PSQL, *args], check=True, **kwargs)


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


def fetch(runtime, url, cache, offline):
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
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return path, {
        "url": url,
        "sha256": digest,
        "bytes": path.stat().st_size,
        "source_modified_utc": dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC).isoformat(),
    }


def load_shape(runtime, path, table, stage):
    print(f"Loading {path.name} into {table}", flush=True)
    command = [
        "docker", "run", "--rm", "--network", "none",
        "--mount", f"type=bind,source={path.parent},target=/inputs,readonly",
        GDAL, "ogr2ogr", "-f", "PGDump", "/vsistdout/",
        f"/vsizip//inputs/{path.name}/{path.stem}.shp",
        "-nln", table, "-t_srs", "EPSG:4326", "-nlt", "PROMOTE_TO_MULTI",
        "-lco", f"SCHEMA={stage}", "-lco", "CREATE_SCHEMA=OFF", "-lco", "DROP_TABLE=OFF",
        "-lco", "GEOMETRY_NAME=geom", "-lco", "FID=gid", "--config", "PG_USE_COPY", "YES",
    ]
    with runtime.spawn(command, stdout=subprocess.PIPE) as loader:
        try:
            psql(runtime, "-f", "-", stdin=loader.stdout)
        finally:
            loader.stdout.close()
        if loader.wait():
            raise subprocess.CalledProcessError(loader.returncode, command)


def tiger_url(year, code, region="us"):
    return f"{TIGER}/TIGER{year}/{code}/tl_{year}_{region}_{code.lower()}.zip"


def load_year(runtime, path, year, stage):
    print(f"Loading daily temperatures for {year}", flush=True)
    with tempfile.TemporaryFile() as filtered, runtime.spawn(
        ["gzip", "-dc", "--", str(path)], stdout=subprocess.PIPE
    ) as archive:
        try:
            runtime.run(
                ["awk", "-F,", '-v', f"year={year}", """
                    $1 ~ /^US/ && $3 ~ /^(TMIN|TMAX|TOBS|TAVG)$/ && $6 == "" && $4 != -9999 {
                        if (NF != 8 || length($1) != 11 || length($2) != 8 ||
                            substr($2, 1, 4) != year || $4 !~ /^-?[0-9]+$/) exit 1
                        print $1 "," $2 "," $4
                    }
                """],
                stdin=archive.stdout, stdout=filtered, check=True,
            )
        finally:
            archive.stdout.close()
        if archive.wait():
            raise subprocess.CalledProcessError(archive.returncode, archive.args)
        filtered.seek(0)
        psql(runtime, "-c", f"\\copy {stage}.daily_readings FROM STDIN WITH (FORMAT csv)", stdin=filtered)

    psql(runtime, "-1", "-c", f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM {stage}.daily_readings) THEN
                RAISE EXCEPTION 'No quality-checked U.S. temperature readings in {year}';
            END IF;
        END $$;
        INSERT INTO {stage}.temperature_observations_by_year
        SELECT observation_date, station_id, {year}, max(value), min(value)
        FROM {stage}.daily_readings GROUP BY observation_date, station_id;
        TRUNCATE {stage}.daily_readings;
    """)


def refresh(runtime, args):
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / ".refresh.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipts = {}

        def source(url):
            path, receipt = fetch(runtime, url, cache, args.offline)
            receipts[path.name] = receipt
            return path

        last_year = args.through_year or latest_year(runtime, f"{NOAA}/by_year/", r'href="(\d{4})\.csv\.gz"')
        tiger_year = args.tiger_year or latest_year(runtime, f"{TIGER}/", r'href="TIGER(\d{4})/"')
        if not 1763 <= args.from_year <= last_year <= runtime.today().year:
            raise ValueError("Weather years must be an ascending range from 1763 to the current year")
        if not 2007 <= tiger_year <= runtime.today().year:
            raise ValueError("TIGER year is outside the supported release years")

        stations = source(f"{NOAA}/ghcnd-stations.txt")
        weather = {year: source(f"{NOAA}/by_year/{year}.csv.gz")
                   for year in range(args.from_year, last_year + 1)}
        shapes = [
            (source(tiger_url(tiger_year, code, region)), table)
            for code, region, table in SHAPES
        ]
        shapes.append((source(EARTH), "countries"))

        # A private staging schema keeps incomplete loads out of public tile endpoints.
        stage = f"map_import_{uuid.uuid4().hex}"
        psql(runtime, "-c", f"CREATE SCHEMA {stage}")
        try:
            psql(runtime, "-v", f"stage={stage}", "-f", "-",
                 input=(DATA / "sql/refresh_stage.sql").read_bytes())
            for path, table in shapes:
                load_shape(runtime, path, table, stage)

            with tempfile.TemporaryDirectory() as temp_dir:
                station_csv = Path(temp_dir) / "stations.csv"
                parse_stations_file(stations, station_csv)
                with station_csv.open("rb") as rows:
                    psql(runtime, "-c", f"""\\copy {stage}.weather_stations
                        (station_id, latitude, longitude, elevation, state, location_description, distance, direction)
                        FROM STDIN WITH (FORMAT csv)""".replace("\n", " "), stdin=rows)
            for year, path in weather.items():
                load_year(runtime, path, year, stage)

            psql(runtime, "-v", f"stage={stage}", "-f", "-",
                 input=(DATA / "sql/refresh_layers.sql").read_bytes())
            publish = (DATA / "sql/refresh_publish.sql").read_bytes()
            migration = (DATA / "sql/get_ws_days_by_temp_observations_range.sql").read_bytes()
            psql(runtime, "-1", "-v", f"stage={stage}", "-v", f"tiger_year={tiger_year}",
                 "-v", f"receipt={json.dumps(receipts, sort_keys=True)}", "-f", "-",
                 input=publish + b"\n" + migration)
        finally:
            psql(runtime, "-c", f"DROP SCHEMA {stage} CASCADE")
    show_status(runtime)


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
        with closing(sqlite3.connect((bundle / filename).as_uri() + "?mode=ro", uri=True)) as connection:
            if not connection.execute("SELECT 1 FROM tiles LIMIT 1").fetchone():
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
    cache.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with (cache / ".refresh.lock").open("w") as lock, tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        bundle = Path(tmp) / "bundle"
        bundle.mkdir()
        sources = {}
        for name, category, layer, zoom in TILESETS:
            url = tiger_url(tiger_year, category) if category else EARTH
            path, receipt = fetch(runtime, url, cache, args.offline)
            sources[name] = receipt
            build_tile(runtime, path, bundle, name, layer, zoom)
        publish_tiles(bundle, output, sources)


def load_postal(runtime, args):
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    url = args.url
    if not url:
        listing = curl(runtime, POSTALPRO, capture_output=True, text=True).stdout
        match = re.search(r'href="([^"]+/zip_locale_detail\.xlsx)"', listing, re.I)
        if not match:
            raise ValueError(f"No ZIP Locale workbook linked from {POSTALPRO}")
        url = urljoin(POSTALPRO, match[1])
    if urlparse(url).netloc != "postalpro.usps.com" or not url.startswith("https://"):
        raise ValueError("Use the official HTTPS PostalPro workbook URL")
    with (cache / ".refresh.lock").open("w") as lock, tempfile.TemporaryDirectory() as temp_dir:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path, receipt = fetch(runtime, url, cache, args.offline)
        result = runtime.run([
            "docker", "run", "--rm", "--network", "none",
            "--mount", f"type=bind,source={cache},target=/inputs,readonly",
            GDAL, "ogr2ogr", "-f", "CSV", "/vsistdout/", f"/inputs/{path.name}", "ZIP_Locale",
            "-oo", "HEADERS=FORCE", "-oo", "FIELD_TYPES=STRING",
        ], check=True, capture_output=True, text=True)
        columns = ("AREA NAME", "AREA CODE", "DISTRICT NAME", "DISTRICT NO", "DELIVERY ZIPCODE",
                   "LOCALE NAME", "PHYSICAL DELV ADDR", "PHYSICAL CITY", "PHYSICAL STATE",
                   "PHYSICAL ZIP", "PHYSICAL ZIP 4")
        rows = csv.DictReader(io.StringIO(result.stdout, newline=""))
        # PostalPro's current workbook has the area name without an area code column.
        missing = set(columns) - {"AREA CODE"} - set(rows.fieldnames or [])
        if missing:
            raise ValueError(f"Missing PostalPro fields: {', '.join(sorted(missing))}")
        parsed = Path(temp_dir) / "zip.csv"
        with parsed.open("w", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(columns)
            count = 0
            for row in rows:
                for name, width in (("DELIVERY ZIPCODE", 5), ("PHYSICAL ZIP", 5), ("PHYSICAL ZIP 4", 4)):
                    value = row[name].strip()
                    row[name] = value.zfill(width) if value.isdigit() else value
                if not re.fullmatch(r"\d{5}", row["DELIVERY ZIPCODE"]):
                    raise ValueError(f"Invalid delivery ZIP on workbook row {count + 2}")
                writer.writerow(row.get(column, "") for column in columns)
                count += 1
        runtime.run(["bash", str(DATA / "scripts/upload_us_zip_codes_data.sh"), str(parsed)], check=True)
    print(json.dumps({**receipt, "zip_locale_rows": count}, indent=2))


def show_status(runtime):
    psql(runtime, "-c", """SELECT refreshed_at, tiger_year, temperature_rows, observation_start,
                         observation_end, counties, weather_areas
                  FROM public.map_refresh_status""")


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


def main(runtime, arguments):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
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
    commands.add_parser("status", help="report the active data's coverage")
    geocoder = commands.add_parser("geocoder-status", help="compare the geocoder with its OSM feed")
    geocoder.add_argument("--replication-url", default=OSM_REPLICATION)
    args = parser.parse_args(arguments)
    if args.command == "status":
        show_status(runtime)
        return
    if args.command == "geocoder-status":
        geocoder_status(runtime, args.replication_url)
        return
    if args.command == "tiles":
        if args.offline and args.tiger_year is None:
            parser.error("tiles --offline requires --tiger-year")
        build_tiles(runtime, args)
        return
    if args.command == "postal":
        if args.offline and not args.url:
            parser.error("postal --offline requires --url")
        load_postal(runtime, args)
        return
    if args.offline and (args.through_year is None or args.tiger_year is None):
        parser.error("--offline requires --through-year and --tiger-year")
    refresh(runtime, args)


if __name__ == "__main__":
    try:
        main(SYSTEM_RUNTIME, sys.argv[1:])
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Refresh failed: {error}", file=sys.stderr)
        sys.exit(1)
