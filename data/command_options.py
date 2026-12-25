"""The commands of refresh.py and their validated options."""

import argparse
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

DATA = Path(__file__).resolve().parent
OSM_REPLICATION = "https://download.geofabrik.de/north-america-updates"


@dataclass(frozen=True)
class PrepareOptions:
    """Create or update the tables of the map database."""


@dataclass(frozen=True)
class RefreshOptions:
    """Load and publish the map data. An unset year means the newest release."""

    cache: Path
    from_year: int
    through_year: int | None
    tiger_year: int | None
    offline: bool

    def __post_init__(self) -> None:
        if self.offline and (self.through_year is None or self.tiger_year is None):
            raise ValueError("--offline requires --through-year and --tiger-year")


@dataclass(frozen=True)
class TileOptions:
    """Build a tile release in a new directory."""

    cache: Path
    output: Path
    tiger_year: int | None
    offline: bool

    def __post_init__(self) -> None:
        if self.offline and self.tiger_year is None:
            raise ValueError("tiles --offline requires --tiger-year")


@dataclass(frozen=True)
class PostalOptions:
    """Load the ZIP codes from the PostalPro workbook, or from a CSV copy of it."""

    cache: Path
    url: str | None
    offline: bool
    file: Path | None

    def __post_init__(self) -> None:
        if self.file and (self.url or self.offline):
            raise ValueError("postal --file cannot be used with --url or --offline")
        if self.offline and not self.url:
            raise ValueError("postal --offline requires --url")


@dataclass(frozen=True)
class SalesTaxOptions:
    """Load every sales tax CSV file of one directory."""

    directory: Path


@dataclass(frozen=True)
class StatusOptions:
    """Report the coverage of the published data."""


@dataclass(frozen=True)
class GeocoderStatusOptions:
    """Compare the geocoder with its OpenStreetMap feed."""

    replication_url: str


CommandOptions: TypeAlias = (
    PrepareOptions | RefreshOptions | TileOptions | PostalOptions | SalesTaxOptions | StatusOptions
    | GeocoderStatusOptions
)


def parse_arguments(description: str | None, arguments: Sequence[str]) -> CommandOptions:
    parser = argparse.ArgumentParser(description=description)
    commands = parser.add_subparsers(required=True)

    def add_command(name: str, options: type, summary: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=summary)
        command.set_defaults(options=options)
        return command

    default_cache = DATA / "src/refresh-cache"
    add_command("prepare", PrepareOptions, "create or update the tables of the map database")
    load = add_command("run", RefreshOptions, "fetch, load, validate and publish map data")
    load.add_argument("--cache", type=Path, default=default_cache)
    load.add_argument("--from-year", type=int, default=2014)
    load.add_argument("--through-year", type=int)
    load.add_argument("--tiger-year", type=int)
    load.add_argument("--offline", action="store_true", help="use files already in the cache")
    tiles = add_command("tiles", TileOptions, "build a versioned bundle for TileServer GL")
    tiles.add_argument("--cache", type=Path, default=default_cache)
    tiles.add_argument("--tiger-year", type=int)
    tiles.add_argument("--offline", action="store_true")
    tiles.add_argument("--output", type=Path, required=True)
    postal = add_command("postal", PostalOptions, "load the current PostalPro ZIP Locale workbook")
    postal.add_argument("--cache", type=Path, default=default_cache)
    postal.add_argument("--url", help="use a recorded PostalPro workbook URL")
    postal.add_argument("--offline", action="store_true")
    postal.add_argument("--file", type=Path, help="load a CSV copy of the workbook, such as data/us_zip_codes.csv")
    taxes = add_command("sales-tax", SalesTaxOptions, "load the Avalara ZIP code CSV files")
    source_data = Path(os.environ.get("MOVING_MAP_DATA", DATA))
    taxes.add_argument("--directory", type=Path, default=source_data / "src/TAXRATES_ZIP5")
    add_command("status", StatusOptions, "report the active data's coverage")
    geocoder = add_command("geocoder-status", GeocoderStatusOptions, "compare the geocoder with its OSM feed")
    geocoder.add_argument("--replication-url", default=OSM_REPLICATION)

    values = vars(parser.parse_args(arguments))
    build_options = values.pop("options")
    try:
        options: CommandOptions = build_options(**values)
    except ValueError as error:
        parser.error(str(error))
    return options
