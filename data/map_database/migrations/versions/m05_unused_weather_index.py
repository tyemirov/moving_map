"""Remove the index that only the former weather tile function used."""

from alembic import op

revision = "unused_weather_index"
down_revision = "source_records"


def upgrade():
    op.drop_index("temperature_observations_by_year_tile_idx", "temperature_observations_by_year", if_exists=True)
