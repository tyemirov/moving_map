"""The deployed tile service prepares the map database before it replaces itself with pg_tileserv."""

import urllib.error
import urllib.request
from dataclasses import dataclass, field

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

import serve_layers
from map_database.errors import MapDatabaseError

ENVIRONMENT = {
    "POSTGRES_HOST": "timescale", "POSTGRES_DB": "map", "POSTGRES_USER": "owner", "POSTGRES_PASSWORD": "p@ss /w:rd%#",
}


PREPARING = "it is being prepared"
FAILED = "its migrations failed, and the log of the tile service has the cause"
UNAVAILABLE = OperationalError("connect", {}, Exception("connection refused"))


class Stopped(Exception):
    """Ends a test in which the preparation never succeeds."""


@dataclass
class FakeDatabase:
    """Refuse a number of connections, fail each preparation with the next failure, and then succeed."""

    failures: list = field(default_factory=list)
    refused: int = 0
    attempts: int = 0

    def connect(self):
        if self.refused:
            self.refused -= 1
            raise UNAVAILABLE

    def prepare(self):
        self.attempts += 1
        if self.attempts <= len(self.failures):
            raise self.failures[self.attempts - 1]
        return ["baseline"]


@dataclass
class FakeNotice:
    answers: list = field(default_factory=list)
    closed: bool = False

    def show(self, status, cause):
        self.answers.append((status, cause))

    def close(self):
        self.closed = True


@pytest.fixture
def notice():
    return FakeNotice()


@pytest.fixture
def serve(notice):
    """Run the service with a clock that only its waits advance."""
    def run(database, environment=ENVIRONMENT, stop_after=None):
        now = [0.0]
        started = []

        def sleep(seconds):
            now[0] += seconds
            if stop_after is not None and now[0] > stop_after:
                raise Stopped

        def replace_process(program, arguments, values):
            assert notice.closed
            started.append((program, arguments, values))

        serve_layers.main(serve_layers.Runtime(
            clock=lambda: now[0], sleep=sleep, open_database=lambda settings: database,
            open_notice=lambda: notice, replace_process=replace_process,
        ), serve_layers.read_environment(environment), environment)
        return started

    return run


def test_the_layers_are_served_after_the_preparation(serve):
    database = FakeDatabase()
    ((program, arguments, values),) = serve(database)
    assert database.attempts == 1
    assert (program, arguments) == ("/app/pg_tileserv", ["/app/pg_tileserv"])
    address = make_url(values["DATABASE_URL"])
    assert address.drivername == "postgresql"
    assert (address.host, address.port, address.database) == ("timescale", 5432, "map")
    assert (address.username, address.password) == ("owner", "p@ss /w:rd%#")
    assert " " not in values["DATABASE_URL"]


def test_the_service_waits_for_a_starting_database(serve, notice):
    assert serve(FakeDatabase(refused=3))
    assert notice.answers == [(503, "it does not accept connections")] * 3 + [(503, PREPARING)]


def test_a_database_that_stays_unavailable_is_a_failure(serve, notice):
    with pytest.raises(Stopped):
        serve(FakeDatabase(refused=1000), stop_after=serve_layers.DATABASE_START_SECONDS + 60)
    assert notice.answers[0][0] == 503
    assert notice.answers[-1] == (500, "it does not accept connections")


@pytest.mark.parametrize("failure", [
    MapDatabaseError("private_name has the unknown migration"),
    # The driver reports a full disk with the class of a refused connection.
    OperationalError("CREATE private_name", {}, Exception("no space left on device")),
    KeyError("private_name"),
])
def test_a_failed_migration_is_reported_and_tried_again(serve, notice, caplog, failure):
    assert serve(FakeDatabase([failure, failure]))
    assert notice.answers == [(503, PREPARING), (500, FAILED)] * 2 + [(503, PREPARING)]
    assert caplog.text.count(str(failure)) == 1


def test_each_missing_setting_is_named(serve):
    with pytest.raises(ValueError, match="Set POSTGRES_HOST, POSTGRES_PASSWORD"):
        serve(FakeDatabase(), {"POSTGRES_DB": "map", "POSTGRES_USER": "owner"})


def test_the_notice_answers_requests_until_it_closes():
    notice = serve_layers.Notice(0)
    address = f"http://127.0.0.1:{notice.server.server_port}/index.json"
    notice.show(500, "a migration failed")
    with pytest.raises(urllib.error.HTTPError) as answer:
        urllib.request.urlopen(address, timeout=10)
    assert (answer.value.code, answer.value.read()) == (500, b"The map database is not ready: a migration failed.\n")
    notice.close()
    with pytest.raises(urllib.error.URLError, match="refused"):
        urllib.request.urlopen(address, timeout=10)
