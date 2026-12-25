"""Build small copies of the public data sources with the GDAL image that the refresh uses."""

import csv
import gzip
import os
import subprocess
from pathlib import Path
from zipfile import ZipFile

from sqlalchemy import Numeric

from boundaries import GDAL, attribute_columns
from map_database.models import (
    Country, ElementarySchoolDistrict, SecondarySchoolDistrict, UnifiedSchoolDistrict, UsCoastline, UsCounty, UsState,
    UsZipcode,
)

TIGER_YEAR = 2026
SQUARE = "POLYGON ((-99 39,-98 39,-98 40,-99 40,-99 39))"
STATIONS = (
    "US000000001  39.5000  -98.5000  100.0 KS FIXTURE 5.2 NNW\n"
    "US000000002  39.5000  -98.4000  100.0 KS FIXTURE\n"
    "CA000000001  50.0000  -98.5000  100.0 MB OTHER\n"
)

# Each source file, its model, and the fields that the tests read.
LAYERS = (
    ("tl_2026_us_county", UsCounty, SQUARE, {"namelsad": "Fixture County", "aland": 1000}),
    ("tl_2026_us_state", UsState, SQUARE, {"name": "Fixture State"}),
    ("tl_2026_us_zcta520", UsZipcode, SQUARE, {"zcta5ce20": "00001"}),
    ("tl_2026_us_coastline", UsCoastline, "LINESTRING (-99 39,-98 39.123456789012)", {"name": "Fixture Coast"}),
    ("tl_2026_06_elsd", ElementarySchoolDistrict, SQUARE, {"name": "Fixture Elementary"}),
    ("tl_2026_06_scsd", SecondarySchoolDistrict, SQUARE, {"name": "Fixture Secondary"}),
    ("tl_2026_06_unsd", UnifiedSchoolDistrict, SQUARE, {"name": "Fixture Unified"}),
    ("ne_10m_admin_0_countries", Country, SQUARE, {"adm0_a3": "USA", "min_zoom": 1.5}),
)


def run_gdal(directory, script):
    subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
         "--mount", f"type=bind,source={directory},target=/work", "--workdir", "/work", GDAL, "sh", "-ec", script],
        check=True,
    )


def field_definition(column_type):
    if not isinstance(column_type, Numeric):
        return f"String({column_type.length})"
    if column_type.scale:
        return f"Real({column_type.precision + 1}.{column_type.scale})"
    return f"Integer64({column_type.precision})"


def write_layer(directory, stem, model, shape, values, definitions=None):
    """Describe one layer as a CSV file with typed fields. A definition of None removes a field."""
    fields = {name: field_definition(column_type) for name, column_type in attribute_columns(model).items()}
    fields = {name: definition for name, definition in {**fields, **(definitions or {})}.items() if definition}
    with (directory / f"{stem}.csv").open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["WKT", *fields])
        if shape:
            writer.writerow([shape, *(values.get(name, "") for name in fields)])
    (directory / f"{stem}.csvt").write_text(",".join(["WKT", *fields.values()]) + "\n")


def pack_layers(directory, cache):
    """Convert the described layers to the zipped shapefiles that the refresh reads."""
    run_gdal(directory, """
        for source in *.csv; do
            ogr2ogr -f "ESRI Shapefile" -a_srs EPSG:4326 -oo KEEP_GEOM_COLUMNS=NO "${source%.csv}.shp" "$source"
        done
    """)
    for source in directory.glob("*.csv"):
        with ZipFile(cache / f"{source.stem}.zip", "w") as archive:
            for suffix in (".shp", ".shx", ".dbf", ".prj"):
                part = source.with_suffix(suffix)
                archive.write(part, part.name)


def write_weather(cache, year, *rows):
    with gzip.open(cache / f"{year}.csv.gz", "wt") as archive:
        archive.writelines(f"{station},{date},{element},{value},,{quality},S,\n"
                           for station, date, element, value, quality in rows)


def write_sources(directory):
    """Fill a refresh cache with one release of every source and return its path."""
    layers = directory / "layers"
    cache = directory / "cache"
    layers.mkdir()
    cache.mkdir()
    for stem, model, shape, values in LAYERS:
        write_layer(layers, stem, model, shape, values)
    pack_layers(layers, cache)
    (cache / "ghcnd-stations.txt").write_text(STATIONS)
    # NOAA can split a date, as it does around February 29.
    write_weather(
        cache, 2025,
        ("US000000001", "20250228", "TMIN", 20, ""),
        ("US000000001", "20250301", "TMAX", 210, ""),
        ("US000000001", "20250228", "TMAX", 200, ""),
        ("US000000001", "20250228", "TMAX", 999, "X"),
        ("US000000002", "20250228", "TAVG", 100, ""),
        ("CA000000001", "20250228", "TMAX", 220, ""),
    )
    write_weather(
        cache, 2026,
        ("US000000001", "20260101", "TMIN", 10, ""),
        ("US000000001", "20260101", "TMAX", 190, ""),
        ("US000000002", "20260101", "TMAX", 310, ""),
    )
    return cache


def write_postal_workbook(rows, directory, cache):
    """Convert the ZIP code fixture to the workbook format of PostalPro."""
    (directory / "zip.csv").write_bytes(Path(rows).read_bytes())
    run_gdal(directory, "ogr2ogr -f XLSX zip_locale_detail.xlsx zip.csv -nln ZIP_Locale -oo AUTODETECT_TYPE=NO")
    (directory / "zip_locale_detail.xlsx").replace(cache / "zip_locale_detail.xlsx")
