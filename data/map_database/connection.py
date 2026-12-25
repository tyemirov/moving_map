"""Find the map database of the selected Compose project."""

import json
import subprocess
from dataclasses import dataclass, field

from sqlalchemy import URL

from .errors import MapDatabaseError

SERVICE = "timescale"
DATABASE_PORT = 5432


@dataclass(frozen=True)
class ConnectionSettings:
    """Where the selected project's database listens, and how to sign in."""

    host: str
    port: int
    database: str
    user: str
    password: str = field(repr=False)

    @property
    def url(self):
        return URL.create("postgresql+psycopg", self.user, self.password, self.host, self.port, self.database)


def published_address(run, compose, service, port):
    """Return the host and port of a running service, or None when the project does not run or publish it."""
    result = run([*compose, "port", service, str(port)], capture_output=True, text=True)
    host, separator, published = result.stdout.strip().rpartition(":")
    if result.returncode or not separator or not published.isdigit() or published == "0":
        return None
    return host.strip("[]"), int(published)


def read_connection_settings(run, compose):
    configuration = json.loads(
        run([*compose, "config", "--format", "json"], check=True, capture_output=True, text=True).stdout
    )
    address = published_address(run, compose, SERVICE, DATABASE_PORT)
    if address is None:
        raise MapDatabaseError(f"The map database of project {configuration['name']} is not running")
    environment = configuration["services"][SERVICE]["environment"]
    return ConnectionSettings(
        *address, environment["POSTGRES_DB"], environment["POSTGRES_USER"], environment["POSTGRES_PASSWORD"],
    )
