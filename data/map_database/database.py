"""Prepare, read, and lock the map database."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Connection, NullPool, create_engine, func, inspect, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from .connection import ConnectionSettings
from .errors import MapDatabaseError
from .loading import MapLoader
from .models import AppliedMigration, MapRefreshStatus

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
# Every command that writes to the map takes this PostgreSQL advisory lock.
WRITER_LOCK = 502806118
CONNECT_TIMEOUT = 10


class MapDatabase:
    """One map database, whether empty, outdated, or current."""

    def __init__(self, settings: ConnectionSettings) -> None:
        self.name = settings.database
        self.engine = create_engine(
            # A closed connection must release its lock and temporary tables, so nothing is pooled.
            settings.url, poolclass=NullPool, hide_parameters=True, connect_args={"connect_timeout": CONNECT_TIMEOUT},
        )
        self.migrations = Config()
        self.migrations.set_main_option("script_location", str(MIGRATIONS))
        self.migrations.attributes["engine"] = self.engine

    def connect(self) -> None:
        """Check that the server accepts connections to this database."""
        with self.engine.connect():
            pass

    def _has_pending_migrations(self) -> bool:
        known = ScriptDirectory.from_config(self.migrations)
        with self.engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
        try:
            known.get_revision(current)
        except CommandError as error:
            raise MapDatabaseError(f"Database {self.name} has the unknown migration {current}. Use newer code") from error
        return current != known.get_current_head()

    def _completed_migrations(self) -> list[str]:
        with Session(self.engine) as session:
            if not inspect(session.connection()).has_table(AppliedMigration.__tablename__):
                return []
            return list(session.scalars(select(AppliedMigration.migration_id).order_by(AppliedMigration.applied_at)))

    def _apply_migrations(self) -> list[str]:
        """Run the pending migrations and return their IDs. The caller holds the lock."""
        if not self._has_pending_migrations():
            return []
        with self.engine.connect() as connection:
            try:
                connection.scalar(select(func.PostGIS_Lib_Version()))
            except ProgrammingError as error:
                raise MapDatabaseError(f"The PostGIS extension is missing in database {self.name}") from error
        completed = self._completed_migrations()
        command.upgrade(self.migrations, "head")
        return [migration for migration in self._completed_migrations() if migration not in completed]

    @contextmanager
    def _lock(self) -> Iterator[Connection]:
        """Hold the writer lock on one connection until the command ends."""
        with self.engine.connect() as connection:
            if not connection.scalar(select(func.pg_try_advisory_lock(WRITER_LOCK))):
                raise MapDatabaseError(f"Another command is changing database {self.name}. Try again when it ends")
            # End the transaction, so that none stays open during downloads.
            connection.commit()
            yield connection

    def prepare(self) -> list[str]:
        """Bring the schema up to date and return the IDs of the migrations that ran."""
        if not self._has_pending_migrations():
            return []
        with self._lock():
            return self._apply_migrations()

    @contextmanager
    def open_loader(self) -> Iterator[MapLoader]:
        """Prepare the database and give exclusive write access to it."""
        with self._lock() as connection:
            applied = self._apply_migrations()
            with Session(connection) as session:
                yield MapLoader(session, applied)

    def read_status(self) -> dict[str, object] | None:
        """Return the published coverage, or None when no map data is published."""
        if self._has_pending_migrations():
            raise MapDatabaseError(f"Database {self.name} is not prepared. Run the prepare command first")
        with Session(self.engine) as session:
            status = session.get(MapRefreshStatus, True)
            if status is None:
                return None
            fields = ("refreshed_at", "tiger_year", "temperature_rows", "observation_start", "observation_end",
                      "counties", "weather_areas")
            return {field: getattr(status, field) for field in fields}
