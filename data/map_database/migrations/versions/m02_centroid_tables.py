"""Store the label points of each boundary layer in a table instead of a materialized view."""

from alembic import op
from sqlalchemy import Column, Integer, MetaData, PrimaryKeyConstraint, String, Table, func, insert, inspect, select
from sqlalchemy.schema import DropView

from map_database.errors import MapDatabaseError
from map_database.geometry import StoredGeometry

revision = "centroid_tables"
down_revision = "baseline"

CENTROIDS = (
    ("us_counties_centroid", "county_name", 100),
    ("us_states_centroid", "name", 100),
    ("us_zipcodes_centroid", "name", 5),
    ("us_ca_elementary_school_districts_centroid", "name", 100),
    ("us_ca_secondary_school_districts_centroid", "name", 100),
    ("us_ca_unified_school_districts_centroid", "name", 100),
)


def copy_view(connection, name, label, width):
    """Replace a materialized view with the table that holds a copy of its rows."""
    view = Table(name, MetaData(), Column("gid", Integer), Column("geom", StoredGeometry("POINT")),
                 Column(label, String(width)))
    copy = Table(f"{name}_table", MetaData(), *(column.copy() for column in view.columns))
    connection.execute(insert(copy).from_select(view.columns.keys(), select(*view.columns)))
    counts = [connection.scalar(select(func.count()).select_from(table)) for table in (view, copy)]
    changed = connection.scalar(select(func.count()).select_from(
        select(*view.columns).except_(select(*copy.columns)).subquery()
    ))
    if counts[0] != counts[1] or changed:
        raise MapDatabaseError(f"The copy of {name} differs from the original")
    connection.execute(DropView(view, materialized=True))


def upgrade():
    connection = op.get_bind()
    views = set(inspect(connection).get_materialized_view_names())
    for name, label, width in CENTROIDS:
        op.create_table(
            f"{name}_table",
            Column("gid", Integer, autoincrement=False), Column("geom", StoredGeometry("POINT")),
            Column(label, String(width)),
            PrimaryKeyConstraint("gid", name=f"{name}_pkey"),
        )
        if name in views:
            copy_view(connection, name, label, width)
        op.rename_table(f"{name}_table", name)
        op.create_index(f"{name}_geom_idx", name, ["geom"], postgresql_using="gist")
