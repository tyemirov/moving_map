"""Shapefile records match the boundary models exactly or stop the refresh."""

import datetime as dt
import io
import json
import subprocess
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import Numeric

from boundaries import attribute_columns, read_boundaries
from map_database.models import Country, UsState

HEADER = [name.upper() for name in attribute_columns(UsState)]


def source_fields(model, **changes):
    fields = {}
    for name, column_type in attribute_columns(model).items():
        if isinstance(column_type, Numeric):
            decimals = {"precision": column_type.scale} if column_type.scale else {}
            fields[name] = {"type": "Real" if decimals else "Integer64",
                            "width": column_type.precision + len(decimals), **decimals}
        else:
            fields[name] = {"type": "String", "width": column_type.length}
    fields.update(changes)
    return [{"name": name.upper(), **field} for name, field in fields.items() if field]


class Conversion:
    """A finished GDAL conversion with fixed output."""

    def __init__(self, output, return_code=0):
        self.stdout = io.BytesIO(output.encode())
        self.returncode = return_code

    def __enter__(self):
        return self

    def __exit__(self, *exception_details):
        self.stdout.close()

    def wait(self):
        return self.returncode


@pytest.fixture
def read(tmp_path):
    def read_model(model, fields, rows=(), return_code=0):
        output = "".join(",".join(f'"{value}"' for value in row) + "\n" for row in [["WKT", *HEADER], *rows])
        description = json.dumps({"layers": [{"fields": fields}]})
        runtime = SimpleNamespace(
            run=lambda command, **options: subprocess.CompletedProcess(command, 0, description),
            spawn=lambda command, **options: Conversion(output, return_code), today=dt.date.today,
        )
        return list(read_boundaries(runtime, tmp_path / "source.zip", model))

    return read_model


def test_records_have_numbers_missing_values_and_file_order(read):
    values = {"NAME": "Kansas", "ALAND": "211753821560"}
    row = ["MULTIPOLYGON EMPTY", *(values.get(name, "") for name in HEADER)]
    first, second = read(UsState, source_fields(UsState), [row, row])
    assert (first["gid"], second["gid"]) == (1, 2)
    assert first["shape"] == "MULTIPOLYGON EMPTY"
    assert (first["name"], first["aland"], first["awater"], first["lsad"]) == (
        "Kansas", Decimal("211753821560"), None, None)
    assert first.keys() == {"gid", "shape", *attribute_columns(UsState)}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": None}, "name is missing"),
        ({"added": {"type": "String", "width": 1}}, "added is not expected"),
        ({"name": {"type": "String", "width": 101}}, "name has 101 characters instead of 100"),
        ({"name": {"type": "Integer", "width": 9}}, "name has type Integer instead of text"),
        ({"aland": {"type": "String", "width": 14}}, "aland has type String instead of a number"),
        ({"aland": {"type": "Integer64", "width": 15}}, "aland has 15 digits and 0 decimals instead of 14 and 0"),
        ({"aland": {"type": "Real", "width": 9, "precision": 1}}, "aland has 8 digits and 1 decimals instead of 14 and 0"),
    ],
)
def test_a_field_that_does_not_fit_stops_the_refresh(read, change, message):
    with pytest.raises(ValueError, match=message):
        read(UsState, source_fields(UsState, **change))


def test_the_current_and_narrower_fields_fit(read):
    assert read(Country, source_fields(Country, pop_est={"type": "Real", "width": 9, "precision": 1})) == []


def test_a_failed_conversion_is_reported(read):
    with pytest.raises(subprocess.CalledProcessError):
        read(UsState, source_fields(UsState), return_code=2)
