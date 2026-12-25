"""Give each integration test its own database and run the real commands against it."""

import itertools
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import NullPool, create_engine, func, select
from sqlalchemy.orm import Session

from map_database.connection import read_connection_settings
from map_database.geometry import StoredGeometry
from map_database.models import Base

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ["bash", str(ROOT / "images/compose.sh")]
COMMAND = [sys.executable, str(ROOT / "data/refresh.py")]
EMPTY_DATABASE = "template_postgis"
TEST_PROJECT = "moving-map-smoke-"


def pytest_sessionstart():
    # The tests create databases and stop services, so they must never reach another project.
    if not os.environ.get("MOVING_MAP_PROJECT", "").startswith(TEST_PROJECT):
        pytest.exit("Run these tests with: make test-integration TESTS=<names>", returncode=2)


class TestDatabase:
    """One database of the test stack, with the commands that use it."""

    __test__ = False

    def __init__(self, settings):
        self.name = settings.database
        self.engine = create_engine(settings.url, poolclass=NullPool)
        self.environment = {**os.environ, "POSTGRES_DB": self.name, "PYTHONDONTWRITEBYTECODE": "1"}

    def start(self, *arguments):
        return subprocess.Popen(
            [*COMMAND, *map(str, arguments)], env=self.environment, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )

    def run(self, *arguments):
        process = self.start(*arguments)
        output, _ = process.communicate(timeout=300)
        return process.returncode, output

    def succeed(self, *arguments):
        status, output = self.run(*arguments)
        assert status == 0, output
        return output

    def fail(self, *arguments):
        status, output = self.run(*arguments)
        assert status == 1, output
        return output

    def session(self):
        return Session(self.engine)

    def rows(self, table):
        """Return every row in key order, with each geometry as text."""
        table = getattr(table, "__table__", table)
        columns = [
            func.ST_AsText(column).label(column.name) if isinstance(column.type, StoredGeometry) else column
            for column in table.columns
        ]
        with self.session() as session:
            return [tuple(row) for row in session.execute(select(*columns).order_by(*table.primary_key.columns))]

    def snapshot(self):
        return {name: self.rows(table) for name, table in Base.metadata.tables.items()}


@pytest.fixture(scope="session")
def create_database():
    settings = read_connection_settings(subprocess.run, COMPOSE)
    numbers = itertools.count(1)

    def create(template=EMPTY_DATABASE):
        name = f"moving_map_test_{next(numbers)}"
        subprocess.run(
            [*COMPOSE, "exec", "-T", "timescale", "createdb", "--username", settings.user, "--template", template, name],
            check=True,
        )
        return TestDatabase(replace(settings, database=name))

    return create
