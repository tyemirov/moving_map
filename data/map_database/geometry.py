"""The geometry column type of the map database."""

from geoalchemy2 import Geometry

WGS84 = 4326
WEB_MERCATOR = 3857


class StoredGeometry(Geometry):
    """A geometry that queries pass on unchanged, instead of as well-known binary."""

    cache_ok = True

    def __init__(self, geometry_type="GEOMETRY", srid=WGS84, **options):
        super().__init__(geometry_type, srid, **{**options, "spatial_index": False})

    def column_expression(self, column):
        return column
