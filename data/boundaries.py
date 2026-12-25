"""Read zipped shapefiles through GDAL as records for the boundary models."""

import csv
import io
import json
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import Numeric
from sqlalchemy.types import TypeEngine

from map_database.loading import Record
from map_database.models import Base

GDAL = "ghcr.io/osgeo/gdal:ubuntu-small-3.13.3"
IDENTITY_FIELDS = ("gid", "geom")
NUMBER_TYPES = ("Integer", "Integer64", "Real")

# Some boundaries are longer than the default limit of one CSV field.
csv.field_size_limit(sys.maxsize)


class ProcessRunner(Protocol):
    """The process access that a conversion needs."""

    @property
    def run(self) -> Callable[..., subprocess.CompletedProcess[Any]]: ...

    @property
    def spawn(self) -> Callable[..., subprocess.Popen[bytes]]: ...


def gdal_command(path: Path, *arguments: str) -> list[str]:
    return [
        "docker", "run", "--rm", "--network", "none",
        "--mount", f"type=bind,source={path.parent},target=/inputs,readonly", GDAL, *arguments,
    ]


def shapefile(path: Path) -> str:
    return f"/vsizip//inputs/{path.name}/{path.stem}.shp"


def attribute_columns(model: type[Base]) -> dict[str, TypeEngine[Any]]:
    return {column.name: column.type for column in model.__table__.columns if column.name not in IDENTITY_FIELDS}


def field_problem(field: dict[str, Any], column_type: TypeEngine[Any]) -> str | None:
    """Explain why a source field does not fit its column, or return None when it fits."""
    if not isinstance(column_type, Numeric):
        if field["type"] != "String":
            return f"has type {field['type']} instead of text"
        if field["width"] > column_type.length:
            return f"has {field['width']} characters instead of {column_type.length}"
        return None
    if field["type"] not in NUMBER_TYPES:
        return f"has type {field['type']} instead of a number"
    decimals = field.get("precision", 0)
    # The width of a decimal field includes the decimal point.
    digits = field["width"] - (1 if decimals else 0)
    if decimals > column_type.scale or digits - decimals > column_type.precision - column_type.scale:
        return f"has {digits} digits and {decimals} decimals instead of {column_type.precision} and {column_type.scale}"
    return None


def check_fields(path: Path, model: type[Base], fields: Iterable[dict[str, Any]]) -> None:
    """Stop before PostgreSQL drops a field or rounds a number without an error."""
    columns = attribute_columns(model)
    source = {field["name"].lower(): field for field in fields}
    problems = [f"{name} is missing" for name in columns if name not in source]
    problems += [f"{name} is not expected" for name in source if name not in columns]
    for name in source.keys() & columns.keys():
        if problem := field_problem(source[name], columns[name]):
            problems.append(f"{name} {problem}")
    if problems:
        raise ValueError(f"The fields of {path.name} do not fit {model.__table__.name}: {'; '.join(sorted(problems))}")


def read_boundaries(runtime: ProcessRunner, path: Path, model: type[Base]) -> Iterator[Record]:
    """Yield each shape in file order, in WGS 84, with the attributes that the model stores."""
    description = runtime.run(
        gdal_command(path, "ogrinfo", "-json", "-so", shapefile(path)), check=True, stdout=subprocess.PIPE, text=True,
    )
    check_fields(path, model, json.loads(description.stdout)["layers"][0]["fields"])
    numbers = {name for name, column_type in attribute_columns(model).items() if isinstance(column_type, Numeric)}
    command = gdal_command(
        path, "ogr2ogr", "-f", "CSV", "/vsistdout/", shapefile(path), "-t_srs", "EPSG:4326",
        "-nlt", "PROMOTE_TO_MULTI", "-lco", "GEOMETRY=AS_WKT", "-lco", "STRING_QUOTING=ALWAYS",
        # Seventeen significant digits keep every coordinate exactly.
        "--config", "OGR_WKT_PRECISION", "17", "--config", "OGR_WKT_ROUND", "NO",
    )
    with runtime.spawn(command, stdout=subprocess.PIPE) as conversion:
        for number, row in enumerate(csv.DictReader(io.TextIOWrapper(conversion.stdout, "utf-8", newline="")), 1):
            record = {name.lower(): value or None for name, value in row.items()}
            record.update({name: Decimal(record[name]) for name in numbers if record[name] is not None})
            yield {"gid": number, "shape": record.pop("wkt"), **record}
        if conversion.wait():
            raise subprocess.CalledProcessError(conversion.returncode, command)
