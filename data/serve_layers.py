#!/usr/bin/env python3
"""Apply the pending migrations of the map database, and then serve its layers with pg_tileserv.

Until the database is ready, each request gets an error that names the cause:
503 while the preparation continues, and 500 after it failed. The service tries again.
"""

import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import NoReturn

from sqlalchemy.exc import OperationalError, SQLAlchemyError

from map_database.connection import DATABASE_PORT, ConnectionSettings
from map_database.database import MapDatabase
from map_database.errors import MapDatabaseError

LOGGER = logging.getLogger("moving_map.serve_layers")
TILE_SERVICE = "/app/pg_tileserv"
TILE_PORT = 7800
# A new or interrupted database needs some time before it accepts connections.
DATABASE_START_SECONDS = 300
RETRY_SECONDS = 5


class Notice:
    """Answer each request with the state of the preparation until pg_tileserv takes the port."""

    def __init__(self, port: int) -> None:
        self.show(503, "it is being prepared")
        notice = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                status, body = notice.answer
                self.send_response(status)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *arguments: object) -> None:
                """The log keeps only the preparation. The health check sends many requests."""

        self.server = ThreadingHTTPServer(("", port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def show(self, status: int, cause: str) -> None:
        self.answer = status, f"The map database is not ready: {cause}.\n".encode()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@dataclass(frozen=True)
class Runtime:
    """The clock, database access, port, and process replacement that the service needs."""

    clock: Callable[[], float]
    sleep: Callable[[float], None]
    open_database: Callable[[ConnectionSettings], MapDatabase]
    open_notice: Callable[[], Notice]
    replace_process: Callable[[str, list[str], Mapping[str, str]], NoReturn]


SYSTEM_RUNTIME = Runtime(
    clock=time.monotonic, sleep=time.sleep, open_database=MapDatabase, open_notice=lambda: Notice(TILE_PORT),
    replace_process=os.execve,
)


def read_environment(environment: Mapping[str, str]) -> ConnectionSettings:
    names = ("POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    missing = [name for name in names if not environment.get(name)]
    if missing:
        raise ValueError(f"Set {', '.join(missing)}")
    host, database, user, password = (environment[name] for name in names)
    return ConnectionSettings(host, DATABASE_PORT, database, user, password)


def prepare(runtime: Runtime, database: MapDatabase, notice: Notice) -> list[str]:
    """Apply the pending migrations and return their IDs. Try again after each failure."""
    unavailable_since: float | None = None
    reported = ""
    while True:
        try:
            return database.prepare()
        except OperationalError as error:
            failure: Exception = error
            now = runtime.clock()
            unavailable_since = now if unavailable_since is None else unavailable_since
            expected = now - unavailable_since < DATABASE_START_SECONDS
            notice.show(503 if expected else 500, "it does not accept connections")
        except MapDatabaseError as error:
            failure, unavailable_since = error, None
            notice.show(500, str(error))
        except SQLAlchemyError as error:
            failure, unavailable_since = error, None
            # The public answer leaves out the statement. The log has it.
            notice.show(500, "a migration failed")
        if str(failure) != reported:
            reported = str(failure)
            LOGGER.error("The map database is not ready, so its layers are not served: %s", reported)
        runtime.sleep(RETRY_SECONDS)


def main(runtime: Runtime, environment: Mapping[str, str]) -> NoReturn:
    settings = read_environment(environment)
    notice = runtime.open_notice()
    applied = prepare(runtime, runtime.open_database(settings), notice)
    LOGGER.info("The map database is ready. Applied migrations: %s", ", ".join(applied) or "none")
    notice.close()
    address = settings.url.set(drivername="postgresql").render_as_string(hide_password=False)
    runtime.replace_process(TILE_SERVICE, [TILE_SERVICE], {**environment, "DATABASE_URL": address})


if __name__ == "__main__":
    logging.basicConfig(format="%(message)s")
    logging.getLogger("moving_map").setLevel(logging.INFO)
    # The first process of a container ignores this signal unless it has a handler.
    signal.signal(signal.SIGTERM, lambda number, frame: sys.exit(0))
    try:
        main(SYSTEM_RUNTIME, os.environ)
    except ValueError as error:
        LOGGER.error("The tile service cannot start: %s", error)
        sys.exit(1)
