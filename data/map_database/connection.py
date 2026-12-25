"""Find the map database of the selected Compose project."""

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeAlias

from sqlalchemy import URL

from .errors import MapDatabaseError

SERVICE = "timescale"
DATABASE_PORT = 5432

RunProcess: TypeAlias = Callable[..., subprocess.CompletedProcess[Any]]


@dataclass(frozen=True)
class ConnectionSettings:
    """Where the selected project's database listens, and how to sign in."""

    host: str
    port: int
    database: str
    user: str
    password: str = field(repr=False)

    @property
    def url(self) -> URL:
        return URL.create("postgresql+psycopg", self.user, self.password, self.host, self.port, self.database)


def published_address(run: RunProcess, compose: Sequence[str], service: str, port: int) -> tuple[str, int] | None:
    """Return the host and port of a running service, or None when the project does not run or publish it."""
    running = run([*compose, "ps", "--services", "--status", "running"], check=True, stdout=subprocess.PIPE, text=True)
    if service not in running.stdout.split():
        return None
    result = run([*compose, "port", service, str(port)], capture_output=True, text=True)
    host, separator, published = result.stdout.strip().rpartition(":")
    if result.returncode or not separator or not published.isdigit() or published == "0":
        return None
    return host.strip("[]"), int(published)


def read_connection_settings(run: RunProcess, compose: Sequence[str]) -> ConnectionSettings:
    configuration = json.loads(
        run([*compose, "config", "--format", "json"], check=True, stdout=subprocess.PIPE, text=True).stdout
    )
    address = published_address(run, compose, SERVICE, DATABASE_PORT)
    if address is None:
        raise MapDatabaseError(f"The map database of project {configuration['name']} is not running")
    environment = configuration["services"][SERVICE]["environment"]
    # Compose writes each dollar sign twice, so that its output is a valid Compose file.
    database, user, password = (
        environment[name].replace("$$", "$") for name in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    )
    return ConnectionSettings(*address, database, user, password)
