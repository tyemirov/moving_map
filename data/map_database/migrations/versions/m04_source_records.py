"""Describe each published source by its release year instead of a checksum."""

import re

from alembic import op
from sqlalchemy import Boolean, Column, MetaData, Table, select, update
from sqlalchemy.dialects.postgresql import JSONB

revision = "source_records"
down_revision = "weather_station_days"

STATUS = Table("map_refresh_status", MetaData(), Column("singleton", Boolean, primary_key=True), Column("sources", JSONB))


def describe(filename, source):
    record = {field: value for field, value in source.items() if field != "sha256"}
    release = re.match(r"(?:tl_)?(\d{4})[_.]", filename)
    return {**record, "release_year": int(release[1])} if release else record


def upgrade():
    connection = op.get_bind()
    for row in connection.execute(select(STATUS.c.singleton, STATUS.c.sources)).all():
        sources = {filename: describe(filename, source) for filename, source in row.sources.items()}
        connection.execute(update(STATUS).where(STATUS.c.singleton == row.singleton).values(sources=sources))
