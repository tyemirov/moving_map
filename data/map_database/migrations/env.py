"""Run each pending migration in its own transaction and record it in applied_migrations."""

from alembic import context
from alembic.runtime.migration import MigrationContext, MigrationInfo
from sqlalchemy import Column, DateTime, MetaData, Table, Text, func, insert

HISTORY = Table(
    "applied_migrations", MetaData(),
    Column("migration_id", Text, primary_key=True), Column("applied_at", DateTime(timezone=True)),
)


def record_migration(ctx: MigrationContext, step: MigrationInfo, **_: object) -> None:
    # Alembic calls this inside the transaction of the migration.
    ctx.connection.execute(insert(HISTORY).values(migration_id=step.up_revision_id, applied_at=func.now()))


with context.config.attributes["engine"].connect() as connection:
    context.configure(connection=connection, transaction_per_migration=True, on_version_apply=record_migration)
    with context.begin_transaction():
        context.run_migrations()
