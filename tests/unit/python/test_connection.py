"""The commands reach only the database of the selected project."""

import json
import subprocess

import pytest

from map_database.connection import published_address, read_connection_settings
from map_database.errors import MapDatabaseError

COMPOSE = ["compose"]
CONFIGURATION = {
    "name": "map-test",
    "services": {"timescale": {"environment": {
        "POSTGRES_DB": "map", "POSTGRES_USER": "owner", "POSTGRES_PASSWORD": "p@ss/word",
    }}},
}


def answer(address, return_code=0):
    """Stand in for Docker Compose with one published address."""

    def run(command, **options):
        if "config" in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(CONFIGURATION))
        return subprocess.CompletedProcess(command, return_code, address)

    return run


def test_settings_use_the_published_port_and_hide_the_password():
    settings = read_connection_settings(answer("127.0.0.1:32768\n"), COMPOSE)
    assert (settings.host, settings.port, settings.database, settings.user) == ("127.0.0.1", 32768, "map", "owner")
    assert settings.url.password == "p@ss/word"
    assert "p@ss" not in repr(settings) + repr(settings.url)


@pytest.mark.parametrize(("address", "return_code"), [("", 1), ("", 0), (":0", 0), ("invalid", 0)])
def test_a_project_without_a_running_database_is_reported(address, return_code):
    with pytest.raises(MapDatabaseError, match="The map database of project map-test is not running"):
        read_connection_settings(answer(address, return_code), COMPOSE)


def test_an_ipv6_address_loses_its_brackets():
    assert published_address(answer("[::1]:7800\n"), COMPOSE, "pg_tileserv", 7800) == ("::1", 7800)
