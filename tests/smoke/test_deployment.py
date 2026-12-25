"""A deployment applies the pending migrations before it serves the layers, or it stops."""

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, func, inspect, select
from sqlalchemy.exc import OperationalError

from conftest import TestDatabase
from deployment import write_compose_project
from former_database import create_former_database
from map_database.connection import ConnectionSettings
from map_database.models import AppliedMigration
from map_fixture import write_tile_release

PROJECT = f"{os.environ['MOVING_MAP_PROJECT']}-deployment"
START_SECONDS = 60
PRIVATE_VALUES = {
    "postgres-database": "moving_map", "postgres-user": "owner",
    # An address must encode these characters.
    "postgres-password": "p@ss /w:rd%#",
}


class Deployment:
    """The deployed services on this computer, with their own volumes."""

    def __init__(self, project_file):
        self.compose = ["docker", "compose", "--project-name", PROJECT, "-f", str(project_file)]

    def run(self, *arguments):
        return subprocess.run([*self.compose, *arguments], capture_output=True, text=True)

    def succeed(self, *arguments):
        result = self.run(*arguments)
        assert result.returncode == 0, result.stderr
        return result.stdout

    def deploy(self, *services):
        return self.run("up", "-d", "--no-build", "--wait", *services)

    def address(self, service, port):
        host, _, published = self.succeed("port", service, str(port)).strip().rpartition(":")
        return host, int(published)

    def open_database(self):
        settings = ConnectionSettings(*self.address("timescale", 5432), *PRIVATE_VALUES.values())
        database = TestDatabase(settings)
        deadline = time.monotonic() + START_SECONDS
        while True:
            try:
                with database.engine.connect():
                    return database
            except OperationalError:
                assert time.monotonic() < deadline
                time.sleep(1)

    def get(self, path):
        host, port = self.address("proxy", 8080)
        try:
            with urllib.request.urlopen(f"http://{host}:{port}{path}", timeout=60) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()


@pytest.fixture
def deployment():
    project_file = Path(os.environ["DEPLOYMENT_PROJECT_FILE"])
    write_compose_project(project_file, PRIVATE_VALUES, os.environ["DEPLOYMENT_TILE_RELEASE"])
    deployment = Deployment(project_file)
    deployment.succeed("build")
    try:
        yield deployment
    finally:
        deployment.succeed("down", "--volumes", "--timeout", "10")


def test_a_pending_migration_runs_before_the_layers_are_served(deployment):
    deployment.succeed("up", "-d", "--no-build", "timescale")
    database = deployment.open_database()
    create_former_database(database)
    assert not inspect(database.engine).has_table(AppliedMigration.__tablename__)

    result = deployment.deploy("pg-tileserv", "proxy")
    assert result.returncode == 0, result.stderr + deployment.succeed("logs", "pg-tileserv")
    assert len(database.rows(AppliedMigration)) == 5
    # The migrations create this layer, and pg_tileserv reads the list of layers when it starts.
    status, headers, body = deployment.get("/pg_tileserv/index.json")
    assert status == 200
    assert "public.weather_station_days" in json.loads(body)
    assert headers.get_all("Access-Control-Allow-Origin") == ["*"]
    with database.session() as session:
        assert session.scalar(select(func.current_setting("dynamic_shared_memory_type"))) == "mmap"

    assert deployment.get("/healthz")[0] == 200
    assert deployment.get("/")[0] == 404
    status, headers, body = deployment.get("/nominatim/status")
    assert (status, headers.get_all("Access-Control-Allow-Origin")) == (502, ["*"])
    assert b"The nominatim service is unavailable" in body


def test_a_failed_migration_stops_the_deployment(deployment):
    deployment.succeed("up", "-d", "--no-build", "timescale")
    database = deployment.open_database()
    counties = Table("us_counties", MetaData(), Column("id", Integer, primary_key=True))
    counties.create(database.engine)

    assert deployment.deploy("pg-tileserv", "proxy").returncode != 0
    assert "us_counties.id is not expected" in deployment.succeed("logs", "pg-tileserv")
    assert not inspect(database.engine).has_table(AppliedMigration.__tablename__)
    status, _, body = deployment.get("/pg_tileserv/index.json")
    assert status == 500
    assert "The map database is not ready: " in body.decode()

    # The running service tries again, so a corrected database needs no restart.
    counties.drop(database.engine)
    deadline = time.monotonic() + START_SECONDS
    while deployment.get("/pg_tileserv/index.json")[0] != 200:
        assert time.monotonic() < deadline
        time.sleep(1)
    assert len(database.rows(AppliedMigration)) == 5


def test_the_tile_archives_are_served_from_a_volume_that_refers_to_a_directory(deployment):
    # The archive needs only the name of the layer.
    write_tile_release(Path(os.environ["DEPLOYMENT_TILE_RELEASE"]), b"")
    deployment.succeed("up", "-d", "--no-build", "tileserver", "proxy")
    deadline = time.monotonic() + START_SECONDS
    while deployment.get("/tileserver/health")[0] != 200:
        assert time.monotonic() < deadline, deployment.succeed("logs", "tileserver")
        time.sleep(1)
    status, headers, body = deployment.get("/tileserver/data/us-counties.json")
    assert (status, headers.get_all("Access-Control-Allow-Origin")) == (200, ["*"])
    assert json.loads(body)["name"] == "Fixture counties"


def test_the_geocoder_does_not_import_into_empty_volumes(deployment):
    assert deployment.deploy("nominatim").returncode != 0
    assert "do not hold a completed Nominatim import" in deployment.succeed("logs", "nominatim")
