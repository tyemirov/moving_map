"""Each service starts alone, and a stopped service affects only its own route."""

import os
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import COMPOSE
from map_database.connection import read_connection_settings
from map_fixture import load_layers

TILE = "/pg_tileserv/public.us_counties/4/3/6.pbf"
STARTUP_SECONDS = 90
# Starting a service needs the volumes, ports, and images of the test stack.
TEST_COMPOSE = [*COMPOSE, "-f", str(Path(__file__).with_name("compose.yml"))]


def compose(*arguments, **environment):
    return subprocess.run(
        [*TEST_COMPOSE, *arguments], check=True, stdout=subprocess.PIPE, text=True, env={**os.environ, **environment},
    ).stdout


class Website:
    """The HTTPS entry point of the test stack."""

    def __init__(self):
        certificate = Path(os.environ["MOVING_MAP_TLS_DIR"]) / "computercat+3.pem"
        self.origin = f"https://{compose('port', 'nginx', '443').strip()}"
        self.security = ssl.create_default_context(cafile=certificate)

    def get(self, path):
        try:
            with urllib.request.urlopen(self.origin + path, context=self.security, timeout=60) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def wait_for(self, path, expected_status):
        deadline = time.monotonic() + STARTUP_SECONDS
        while True:
            try:
                status, body = self.get(path)
            except urllib.error.URLError as error:
                status, body = None, str(error)
            if status == expected_status:
                return body
            assert time.monotonic() < deadline, f"{path} returned {status}: {body}"
            time.sleep(1)


@pytest.fixture
def website_without_database(create_database):
    """Start nginx and pg_tileserv while the database is stopped."""
    database = create_database()
    database.succeed("prepare")
    with database.session() as session, session.begin():
        load_layers(session)
    settings = read_connection_settings(subprocess.run, COMPOSE)
    try:
        compose("stop", "timescale")
        compose("up", "-d", "--no-build", "nginx", "pg_tileserv", MOVING_MAP_DATABASE_URL=(
            f"postgresql://{settings.user}:{settings.password}@timescale/{database.name}"
        ))
        yield Website()
    finally:
        compose("rm", "--stop", "--force", "nginx", "pg_tileserv")
        compose("up", "-d", "--no-build", "--wait", "timescale")


def test_the_page_and_the_tiles_do_not_depend_on_the_start_order(website_without_database):
    website = website_without_database
    assert b"<title>Moving Map</title>" in website.wait_for("/", 200)
    for service in ("pg_tileserv", "tileserver", "nominatim"):
        status, body = website.get(f"/{service}/")
        assert status == 502
        assert f"The {service} service is unavailable" in body.decode()

    compose("up", "-d", "--no-build", "--wait", "timescale")
    assert len(website.wait_for(TILE, 200)) > 0
    status, body = website.get("/nominatim/status")
    assert status == 502
    assert b"nominatim" in body

    compose("stop", "timescale")
    status, body = website.get(TILE)
    assert status == 500
    assert website.get("/")[0] == 200
    compose("up", "-d", "--no-build", "--wait", "timescale")
    assert len(website.wait_for(TILE, 200)) > 0
