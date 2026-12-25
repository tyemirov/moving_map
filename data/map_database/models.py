"""The current shape of every table that Moving Map owns."""

from collections.abc import Mapping
from typing import Any, TypeAlias

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Double, Index, Integer, Numeric,
    PrimaryKeyConstraint, String, Table, Text, UniqueConstraint, and_, extract, true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, mapped_column

from .geometry import StoredGeometry

FieldSize: TypeAlias = int | tuple[int, int]

# Source fields of each boundary layer. A number is the width of a text field.
# A pair is the precision and scale of a number field.
COUNTY_FIELDS: dict[str, FieldSize] = {
    "statefp": 2, "countyfp": 3, "countyns": 8, "geoid": 5, "geoidfq": 14, "name": 100,
    "namelsad": 100, "lsad": 2, "classfp": 2, "mtfcc": 5, "csafp": 3, "cbsafp": 5, "metdivfp": 5,
    "funcstat": 1, "aland": (14, 0), "awater": (14, 0), "intptlat": 11, "intptlon": 12,
}
STATE_FIELDS: dict[str, FieldSize] = {
    "region": 2, "division": 2, "statefp": 2, "statens": 8, "geoid": 2, "geoidfq": 11, "stusps": 2,
    "name": 100, "lsad": 2, "mtfcc": 5, "funcstat": 1, "aland": (14, 0), "awater": (14, 0),
    "intptlat": 11, "intptlon": 12,
}
ZIP_FIELDS: dict[str, FieldSize] = {
    "zcta5ce20": 5, "geoid20": 5, "geoidfq20": 14, "classfp20": 2, "mtfcc20": 5, "funcstat20": 1,
    "aland20": (14, 0), "awater20": (14, 0), "intptlat20": 11, "intptlon20": 12,
}
COASTLINE_FIELDS: dict[str, FieldSize] = {"name": 100, "mtfcc": 5}
COUNTRY_FIELDS: dict[str, FieldSize] = {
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


def school_district_fields(code_field: str) -> dict[str, FieldSize]:
    return {
        "statefp": 2, code_field: 5, "geoid": 7, "geoidfq": 16, "name": 100, "lsad": 2, "lograde": 2,
        "higrade": 2, "mtfcc": 5, "sdtyp": 1, "funcstat": 1, "aland": (14, 0), "awater": (14, 0),
        "intptlat": 11, "intptlon": 12,
    }


class Base(DeclarativeBase):
    """The base of all map database models."""


def field_type(size: FieldSize) -> String | Numeric[Any]:
    return String(size) if isinstance(size, int) else Numeric(*size)


def boundary_table(name: str, fields: Mapping[str, FieldSize], geometry_type: str = "MULTIPOLYGON") -> Table:
    return Table(
        name, Base.metadata,
        Column("gid", Integer),
        Column("geom", StoredGeometry(geometry_type)),
        *(Column(field, field_type(size)) for field, size in fields.items()),
        PrimaryKeyConstraint("gid", name=f"{name}_pk"),
        Index(f"{name}_geom_geom_idx", "geom", postgresql_using="gist"),
    )


def centroid_table(name: str, label: Column[str]) -> Table:
    return Table(
        name, Base.metadata,
        Column("gid", Integer, primary_key=True, autoincrement=False),
        Column("geom", StoredGeometry("POINT")),
        Column(label.name, String(label.type.length)),
        PrimaryKeyConstraint("gid", name=f"{name}_pkey"),
        Index(f"{name}_geom_idx", "geom", postgresql_using="gist"),
    )


class UsCounty(Base):
    __table__ = boundary_table("us_counties", COUNTY_FIELDS)


class UsState(Base):
    __table__ = boundary_table("us_states", STATE_FIELDS)


class UsZipcode(Base):
    __table__ = boundary_table("us_zipcodes", ZIP_FIELDS)


class UsCoastline(Base):
    __table__ = boundary_table("us_coastline", COASTLINE_FIELDS, "MULTILINESTRING")


class ElementarySchoolDistrict(Base):
    __table__ = boundary_table("us_ca_elementary_school_districts", school_district_fields("elsdlea"))


class SecondarySchoolDistrict(Base):
    __table__ = boundary_table("us_ca_secondary_school_districts", school_district_fields("scsdlea"))


class UnifiedSchoolDistrict(Base):
    __table__ = boundary_table("us_ca_unified_school_districts", school_district_fields("unsdlea"))


class Country(Base):
    __table__ = boundary_table("countries", COUNTRY_FIELDS)


class UsCountyCentroid(Base):
    __table__ = centroid_table("us_counties_centroid", Column("county_name", String(100)))


class UsStateCentroid(Base):
    __table__ = centroid_table("us_states_centroid", Column("name", String(100)))


class UsZipcodeCentroid(Base):
    __table__ = centroid_table("us_zipcodes_centroid", Column("name", String(5)))


class ElementarySchoolDistrictCentroid(Base):
    __table__ = centroid_table("us_ca_elementary_school_districts_centroid", Column("name", String(100)))


class SecondarySchoolDistrictCentroid(Base):
    __table__ = centroid_table("us_ca_secondary_school_districts_centroid", Column("name", String(100)))


class UnifiedSchoolDistrictCentroid(Base):
    __table__ = centroid_table("us_ca_unified_school_districts_centroid", Column("name", String(100)))


# Each centroid layer, its boundary layer, and the boundary field that labels it.
CENTROIDS = (
    (UsCountyCentroid, UsCounty, "namelsad"),
    (UsStateCentroid, UsState, "name"),
    (UsZipcodeCentroid, UsZipcode, "zcta5ce20"),
    (ElementarySchoolDistrictCentroid, ElementarySchoolDistrict, "name"),
    (SecondarySchoolDistrictCentroid, SecondarySchoolDistrict, "name"),
    (UnifiedSchoolDistrictCentroid, UnifiedSchoolDistrict, "name"),
)


class WeatherStation(Base):
    """A NOAA station in the United States."""

    __tablename__ = "weather_stations"

    station_id = mapped_column(Text, primary_key=True)
    latitude = mapped_column(Double, nullable=False)
    longitude = mapped_column(Double, nullable=False)
    elevation = mapped_column(Double)
    state = mapped_column(Text)
    location_description = mapped_column(Text)
    distance = mapped_column(Double)
    direction = mapped_column(Text)
    geom = mapped_column(StoredGeometry("POINT"))

    __table_args__ = (
        CheckConstraint(latitude.column.between(-90, 90), name="weather_stations_latitude_check"),
        CheckConstraint(longitude.column.between(-180, 180), name="weather_stations_longitude_check"),
        PrimaryKeyConstraint("station_id", name="weather_stations_pkey"),
        Index("weather_stations_geom_idx", "geom", postgresql_using="gist"),
    )


class TemperatureObservation(Base):
    """The warmest and coldest quality-checked reading of a station on one day, in tenths of a degree Celsius."""

    __tablename__ = "temperature_observations_by_year"

    observation_date = mapped_column(Date, primary_key=True)
    station_id = mapped_column(Text, primary_key=True)
    observation_year = mapped_column(Integer, nullable=False)
    tmax = mapped_column(Integer, nullable=False)
    tmin = mapped_column(Integer, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("station_id", "observation_date", name="temperature_observations_by_year_pkey"),
        CheckConstraint(
            and_(observation_year.column == extract("year", observation_date.column), tmax.column >= tmin.column),
            name="temperature_observations_by_year_check",
        ),
    )


class WeatherStationArea(Base):
    """The part of the United States that is nearest to one station."""

    __tablename__ = "temperature_weather_stations_areas"

    station_id = mapped_column(Text, primary_key=True)
    geom = mapped_column(StoredGeometry("MULTIPOLYGON"), nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("station_id", name="temperature_weather_stations_areas_pkey"),
        Index("temperature_weather_stations_areas_geom_idx", "geom", postgresql_using="gist"),
    )


class WeatherStationDays(Base):
    """The weather layer: average days per year in the map's temperature range around one station."""

    __tablename__ = "weather_station_days"

    station_id = mapped_column(Text, primary_key=True)
    avg_matching_days_per_year = mapped_column(Integer, nullable=False)
    geom = mapped_column(StoredGeometry("MULTIPOLYGON"), nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("station_id", name="weather_station_days_pkey"),
        Index("weather_station_days_geom_idx", "geom", postgresql_using="gist"),
    )


class MapRefreshStatus(Base):
    """The sources and coverage of the published map. The table has at most one row."""

    __tablename__ = "map_refresh_status"

    singleton = mapped_column(Boolean, primary_key=True, server_default=true())
    refreshed_at = mapped_column(DateTime(timezone=True), nullable=False)
    tiger_year = mapped_column(Integer, nullable=False)
    temperature_rows = mapped_column(BigInteger, nullable=False)
    observation_start = mapped_column(Date, nullable=False)
    observation_end = mapped_column(Date, nullable=False)
    counties = mapped_column(BigInteger, nullable=False)
    weather_areas = mapped_column(BigInteger, nullable=False)
    sources = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("singleton", name="map_refresh_status_pkey"),
        CheckConstraint(singleton.column, name="map_refresh_status_singleton_check"),
    )


class PostalCode(Base):
    """One delivery ZIP code of the PostalPro workbook."""

    __tablename__ = "us_zip_codes_data"

    id = mapped_column(Integer, primary_key=True)
    area_name = mapped_column(Text)
    area_code = mapped_column(Text)
    district_name = mapped_column(Text)
    district_no = mapped_column(Text)
    delivery_zipcode = mapped_column(Text)
    locale_name = mapped_column(Text)
    physical_delv_addr = mapped_column(Text)
    physical_city = mapped_column(Text)
    physical_state = mapped_column(Text)
    physical_zip = mapped_column(Text)
    physical_zip4 = mapped_column(Text)

    __table_args__ = (PrimaryKeyConstraint("id", name="us_zip_codes_data_pkey"),)


class SalesTax(Base):
    """The estimated sales tax rates of one tax region in one ZIP code."""

    __tablename__ = "sales_taxes"

    id = mapped_column(Integer, primary_key=True)
    state = mapped_column(Text, nullable=False)
    zipcode = mapped_column(Text, nullable=False)
    tax_region_name = mapped_column(Text)
    estimated_combined_rate = mapped_column(Double)
    state_rate = mapped_column(Double)
    estimated_county_rate = mapped_column(Double)
    estimated_city_rate = mapped_column(Double)
    estimated_special_rate = mapped_column(Double)
    risk_level = mapped_column(Integer)
    geom = mapped_column(StoredGeometry("MULTIPOLYGON"))

    __table_args__ = (
        PrimaryKeyConstraint("id", name="sales_taxes_pkey"),
        UniqueConstraint("zipcode", "tax_region_name", name="sales_taxes_zipcode_tax_region_name_key"),
        Index("idx_sales_taxes_zipcode", "zipcode"),
        Index("idx_sales_taxes_tax_region_name", "tax_region_name"),
        Index("idx_sales_taxes_geom", "geom", postgresql_using="gist"),
    )


class AppliedMigration(Base):
    """One completed migration. Rows are never changed or removed."""

    __tablename__ = "applied_migrations"

    migration_id = mapped_column(Text, primary_key=True)
    applied_at = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (PrimaryKeyConstraint("migration_id", name="applied_migrations_pkey"),)
