"""The source releases that the map data comes from."""

import datetime as dt
from collections.abc import Iterator
from dataclasses import InitVar, dataclass
from pathlib import Path
from typing import TypeAlias

TIGER = "https://www2.census.gov/geo/tiger"
# The first year of the NOAA archive, and the first TIGER release with shapefiles.
FIRST_WEATHER_YEAR = 1763
FIRST_TIGER_YEAR = 2007

SourceRecord: TypeAlias = dict[str, str | int]


@dataclass(frozen=True)
class WeatherYears:
    """The consecutive years of daily temperatures that a refresh loads."""

    first: int
    last: int
    today: InitVar[dt.date]

    def __post_init__(self, today: dt.date) -> None:
        if not FIRST_WEATHER_YEAR <= self.first <= self.last <= today.year:
            raise ValueError(f"Weather years must be an ascending range from {FIRST_WEATHER_YEAR} to the current year")

    def __iter__(self) -> Iterator[int]:
        return iter(range(self.first, self.last + 1))

    def __contains__(self, year: int) -> bool:
        return self.first <= year <= self.last


@dataclass(frozen=True)
class TigerRelease:
    """One yearly release of the Census boundaries."""

    year: int
    today: InitVar[dt.date]

    def __post_init__(self, today: dt.date) -> None:
        if not FIRST_TIGER_YEAR <= self.year <= today.year:
            raise ValueError(f"The TIGER year must be from {FIRST_TIGER_YEAR} to the current year")

    def url(self, category: str, region: str = "us") -> str:
        return f"{TIGER}/TIGER{self.year}/{category}/tl_{self.year}_{region}_{category.lower()}.zip"


@dataclass(frozen=True)
class Source:
    """One downloaded source file and where it came from."""

    path: Path
    url: str
    release_year: int | None = None

    def __post_init__(self) -> None:
        if not self.path.is_file() or self.path.stat().st_size == 0:
            raise ValueError(f"Missing cached source {self.path}")

    def record(self) -> SourceRecord:
        """Describe the source for the refresh status and the tile release."""
        details = self.path.stat()
        record: SourceRecord = {
            "url": self.url, "bytes": details.st_size,
            "source_modified_utc": dt.datetime.fromtimestamp(details.st_mtime, dt.UTC).isoformat(),
        }
        return record if self.release_year is None else {**record, "release_year": self.release_year}
