"""Create the tables of the first recorded schema, or check that they already have its shape."""

from alembic import op
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Double, Index, Integer, MetaData, Numeric,
    PrimaryKeyConstraint, String, Table, Text, UniqueConstraint, and_, column, extract, inspect, true,
)
from sqlalchemy.dialects.postgresql import JSONB

from map_database.errors import MapDatabaseError
from map_database.geometry import StoredGeometry

revision = "baseline"
down_revision = None

# Source fields of each boundary layer. A number is the width of a text field.
# A pair is the precision and scale of a number field.
COUNTY_FIELDS = {
    "statefp": 2, "countyfp": 3, "countyns": 8, "geoid": 5, "geoidfq": 14, "name": 100,
    "namelsad": 100, "lsad": 2, "classfp": 2, "mtfcc": 5, "csafp": 3, "cbsafp": 5, "metdivfp": 5,
    "funcstat": 1, "aland": (14, 0), "awater": (14, 0), "intptlat": 11, "intptlon": 12,
}
STATE_FIELDS = {
    "region": 2, "division": 2, "statefp": 2, "statens": 8, "geoid": 2, "geoidfq": 11, "stusps": 2,
    "name": 100, "lsad": 2, "mtfcc": 5, "funcstat": 1, "aland": (14, 0), "awater": (14, 0),
    "intptlat": 11, "intptlon": 12,
}
ZIP_FIELDS = {
    "zcta5ce20": 5, "geoid20": 5, "geoidfq20": 14, "classfp20": 2, "mtfcc20": 5, "funcstat20": 1,
    "aland20": (14, 0), "awater20": (14, 0), "intptlat20": 11, "intptlon20": 12,
}
COASTLINE_FIELDS = {"name": 100, "mtfcc": 5}
COUNTRY_FIELDS = {
    "featurecla": 15, "scalerank": (1, 0), "labelrank": (2, 0), "sovereignt": 32, "sov_a3": 3,
    "adm0_dif": (1, 0), "level": (1, 0), "type": 17, "tlc": 1, "admin": 36, "adm0_a3": 3,
    "geou_dif": (1, 0), "geounit": 36, "gu_a3": 3, "su_dif": (1, 0), "subunit": 36, "su_a3": 3,
    "brk_diff": (1, 0), "name": 29, "name_long": 36, "brk_a3": 3, "brk_name": 32, "brk_group": 17,
    "abbrev": 16, "postal": 4, "formal_en": 52, "formal_fr": 35, "name_ciawf": 45, "note_adm0": 16,
    "note_brk": 63, "name_sort": 36, "name_alt": 19, "mapcolor7": (1, 0), "mapcolor8": (1, 0),
    "mapcolor9": (1, 0), "mapcolor13": (3, 0), "pop_est": (11, 1), "pop_rank": (2, 0),
    "pop_year": (4, 0), "gdp_md": (8, 0), "gdp_year": (4, 0), "economy": 26, "income_grp": 23,
    "fips_10": 3, "iso_a2": 5, "iso_a2_eh": 3, "iso_a3": 3, "iso_a3_eh": 3, "iso_n3": 3,
    "iso_n3_eh": 3, "un_a3": 4, "wb_a2": 3, "wb_a3": 3, "woe_id": (8, 0), "woe_id_eh": (8, 0),
    "woe_note": 167, "adm0_iso": 3, "adm0_diff": 1, "adm0_tlc": 3, "adm0_a3_us": 3, "adm0_a3_fr": 3,
    "adm0_a3_ru": 3, "adm0_a3_es": 3, "adm0_a3_cn": 3, "adm0_a3_tw": 3, "adm0_a3_in": 3,
    "adm0_a3_np": 3, "adm0_a3_pk": 3, "adm0_a3_de": 3, "adm0_a3_gb": 3, "adm0_a3_br": 3,
    "adm0_a3_il": 3, "adm0_a3_ps": 3, "adm0_a3_sa": 3, "adm0_a3_eg": 3, "adm0_a3_ma": 3,
    "adm0_a3_pt": 3, "adm0_a3_ar": 3, "adm0_a3_jp": 3, "adm0_a3_ko": 3, "adm0_a3_vn": 3,
    "adm0_a3_tr": 3, "adm0_a3_id": 3, "adm0_a3_pl": 3, "adm0_a3_gr": 3, "adm0_a3_it": 3,
    "adm0_a3_nl": 3, "adm0_a3_se": 3, "adm0_a3_bd": 3, "adm0_a3_ua": 3, "adm0_a3_un": (3, 0),
    "adm0_a3_wb": (3, 0), "continent": 23, "region_un": 10, "subregion": 25, "region_wb": 26,
    "name_len": (2, 0), "long_len": (2, 0), "abbrev_len": (2, 0), "tiny": (3, 0),
    "homepart": (3, 0), "min_zoom": (2, 1), "min_label": (2, 1), "max_label": (3, 1),
    "label_x": (10, 6), "label_y": (9, 6), "ne_id": (10, 0), "wikidataid": 8, "name_ar": 72,
    "name_bn": 148, "name_de": 46, "name_en": 44, "name_es": 44, "name_fa": 66, "name_fr": 54,
    "name_el": 86, "name_he": 78, "name_hi": 126, "name_hu": 52, "name_id": 46, "name_it": 48,
    "name_ja": 63, "name_ko": 47, "name_nl": 49, "name_pl": 47, "name_pt": 43, "name_ru": 86,
    "name_sv": 57, "name_tr": 42, "name_uk": 91, "name_ur": 67, "name_vi": 56, "name_zh": 33,
    "name_zht": 33, "fclass_iso": 24, "tlc_diff": 1, "fclass_tlc": 21, "fclass_us": 30,
    "fclass_fr": 18, "fclass_ru": 14, "fclass_es": 18, "fclass_cn": 24, "fclass_tw": 15,
    "fclass_in": 14, "fclass_np": 24, "fclass_pk": 15, "fclass_de": 18, "fclass_gb": 18,
    "fclass_br": 12, "fclass_il": 15, "fclass_ps": 15, "fclass_sa": 15, "fclass_eg": 24,
    "fclass_ma": 24, "fclass_pt": 18, "fclass_ar": 12, "fclass_jp": 18, "fclass_ko": 18,
    "fclass_vn": 12, "fclass_tr": 18, "fclass_id": 24, "fclass_pl": 18, "fclass_gr": 18,
    "fclass_it": 18, "fclass_nl": 18, "fclass_se": 18, "fclass_bd": 24, "fclass_ua": 18,
}


def school_district_fields(code_field):
    return {
        "statefp": 2, code_field: 5, "geoid": 7, "geoidfq": 16, "name": 100, "lsad": 2, "lograde": 2,
        "higrade": 2, "mtfcc": 5, "sdtyp": 1, "funcstat": 1, "aland": (14, 0), "awater": (14, 0),
        "intptlat": 11, "intptlon": 12,
    }


BASELINE = MetaData()


def boundary_table(name, fields, geometry_type="MULTIPOLYGON"):
    Table(
        name, BASELINE,
        Column("gid", Integer),
        Column("geom", StoredGeometry(geometry_type)),
        *(Column(field, String(size) if isinstance(size, int) else Numeric(*size))
          for field, size in fields.items()),
        PrimaryKeyConstraint("gid", name=f"{name}_pk"),
        Index(f"{name}_geom_geom_idx", "geom", postgresql_using="gist"),
    )


boundary_table("us_counties", COUNTY_FIELDS)
boundary_table("us_states", STATE_FIELDS)
boundary_table("us_zipcodes", ZIP_FIELDS)
boundary_table("us_coastline", COASTLINE_FIELDS, "MULTILINESTRING")
boundary_table("us_ca_elementary_school_districts", school_district_fields("elsdlea"))
boundary_table("us_ca_secondary_school_districts", school_district_fields("scsdlea"))
boundary_table("us_ca_unified_school_districts", school_district_fields("unsdlea"))
boundary_table("countries", COUNTRY_FIELDS)
Table(
    "weather_stations", BASELINE,
    Column("station_id", Text),
    Column("latitude", Double, nullable=False),
    Column("longitude", Double, nullable=False),
    Column("elevation", Double),
    Column("state", Text),
    Column("location_description", Text),
    Column("distance", Double),
    Column("direction", Text),
    Column("geom", StoredGeometry("POINT")),
    PrimaryKeyConstraint("station_id", name="weather_stations_pkey"),
    CheckConstraint(column("latitude").between(-90, 90), name="weather_stations_latitude_check"),
    CheckConstraint(column("longitude").between(-180, 180), name="weather_stations_longitude_check"),
    Index("weather_stations_geom_idx", "geom", postgresql_using="gist"),
)
Table(
    "temperature_observations_by_year", BASELINE,
    Column("observation_date", Date),
    Column("station_id", Text),
    Column("observation_year", Integer, nullable=False),
    Column("tmax", Integer, nullable=False),
    Column("tmin", Integer, nullable=False),
    PrimaryKeyConstraint("station_id", "observation_date", name="temperature_observations_by_year_pkey"),
    CheckConstraint(
        and_(column("observation_year") == extract("year", column("observation_date")),
             column("tmax") >= column("tmin")),
        name="temperature_observations_by_year_check",
    ),
)
Table(
    "temperature_weather_stations_areas", BASELINE,
    Column("station_id", Text),
    Column("geom", StoredGeometry("MULTIPOLYGON"), nullable=False),
    PrimaryKeyConstraint("station_id", name="temperature_weather_stations_areas_pkey"),
    Index("temperature_weather_stations_areas_geom_idx", "geom", postgresql_using="gist"),
)
Table(
    "map_refresh_status", BASELINE,
    Column("singleton", Boolean, server_default=true()),
    Column("refreshed_at", DateTime(timezone=True), nullable=False),
    Column("tiger_year", Integer, nullable=False),
    Column("temperature_rows", BigInteger, nullable=False),
    Column("observation_start", Date, nullable=False),
    Column("observation_end", Date, nullable=False),
    Column("counties", BigInteger, nullable=False),
    Column("weather_areas", BigInteger, nullable=False),
    Column("sources", JSONB, nullable=False),
    PrimaryKeyConstraint("singleton", name="map_refresh_status_pkey"),
    CheckConstraint(column("singleton", Boolean), name="map_refresh_status_singleton_check"),
)
Table(
    "us_zip_codes_data", BASELINE,
    Column("id", Integer),
    *(Column(field, Text) for field in (
        "area_name", "area_code", "district_name", "district_no", "delivery_zipcode", "locale_name",
        "physical_delv_addr", "physical_city", "physical_state", "physical_zip", "physical_zip4",
    )),
    PrimaryKeyConstraint("id", name="us_zip_codes_data_pkey"),
)
Table(
    "sales_taxes", BASELINE,
    Column("id", Integer),
    Column("state", Text, nullable=False),
    Column("zipcode", Text, nullable=False),
    Column("tax_region_name", Text),
    *(Column(field, Double) for field in (
        "estimated_combined_rate", "state_rate", "estimated_county_rate", "estimated_city_rate",
        "estimated_special_rate",
    )),
    Column("risk_level", Integer),
    Column("geom", StoredGeometry("MULTIPOLYGON")),
    PrimaryKeyConstraint("id", name="sales_taxes_pkey"),
    UniqueConstraint("zipcode", "tax_region_name", name="sales_taxes_zipcode_tax_region_name_key"),
    Index("idx_sales_taxes_zipcode", "zipcode"),
    Index("idx_sales_taxes_tax_region_name", "tax_region_name"),
    Index("idx_sales_taxes_geom", "geom", postgresql_using="gist"),
)

COLUMN_DIFFERENCES = {
    "add_column": "is missing", "remove_column": "is not expected",
    "modify_type": "has another type", "modify_nullable": "has another null rule",
}


def column_differences(connection, tables):
    """Name each column of an existing table that differs from the baseline."""

    def include(name, type_, _):
        return type_ != "table" or name in tables

    context = MigrationContext.configure(connection, opts={"compare_type": True, "include_name": include})
    for difference in compare_metadata(context, BASELINE):
        # Alembic groups the changes of one column in a list and reports other changes as tuples.
        for change in difference if isinstance(difference, list) else [difference]:
            if change[0] in COLUMN_DIFFERENCES:
                name = change[3] if isinstance(change[3], str) else change[3].name
                yield f"{change[2]}.{name} {COLUMN_DIFFERENCES[change[0]]}"


def size_differences(database, tables):
    """Name each text or number column with another limit. Alembic does not report a missing limit."""
    for name in sorted(tables):
        found = {column["name"]: column["type"] for column in database.get_columns(name)}
        for expected in BASELINE.tables[name].columns:
            limits = [
                tuple(getattr(column_type, limit, None) for limit in ("length", "precision", "scale"))
                for column_type in (expected.type, found.get(expected.name, expected.type))
            ]
            if isinstance(expected.type, (String, Numeric)) and limits[0] != limits[1]:
                yield f"{name}.{expected.name} {COLUMN_DIFFERENCES['modify_type']}"


def primary_key_differences(database, tables):
    for name in sorted(tables):
        if database.get_pk_constraint(name)["constrained_columns"] != list(BASELINE.tables[name].primary_key.columns.keys()):
            yield f"{name} has another primary key"


def upgrade():
    op.create_table(
        "applied_migrations",
        Column("migration_id", Text), Column("applied_at", DateTime(timezone=True), nullable=False),
        PrimaryKeyConstraint("migration_id", name="applied_migrations_pkey"),
    )
    connection = op.get_bind()
    database = inspect(connection)
    existing = set(database.get_table_names()) & set(BASELINE.tables)
    differences = [
        *column_differences(connection, existing), *size_differences(database, existing),
        *primary_key_differences(database, existing),
    ]
    if differences:
        raise MapDatabaseError(f"The existing map tables have another shape: {'; '.join(dict.fromkeys(differences))}")
    BASELINE.create_all(connection, tables=[table for name, table in BASELINE.tables.items() if name not in existing])
