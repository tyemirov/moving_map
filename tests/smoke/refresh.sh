#!/usr/bin/env bash

check_data_refresh() {
    local root=$1 database=moving_map_refresh_test stage=refresh_fixture
    printf 'Checking the data refresh through a new year and testing failed publication.\n'
    run_psql -c "CREATE DATABASE $database"
    run_psql -d "$database" -c "CREATE SCHEMA $stage"
    run_psql -d "$database" -v "stage=$stage" -f - < "$root/data/sql/refresh_stage.sql"
    run_psql -d "$database" -f - <<'SQL'
SET search_path TO refresh_fixture, public;
CREATE TABLE us_counties AS
SELECT 1 AS gid, 'Fixture County'::text AS namelsad, '00001'::text AS zcta5ce20, 'Fixture'::text AS name,
       ST_Multi(ST_MakeEnvelope(-99, 39, -98, 40, 4326))::geometry(MultiPolygon, 4326) AS geom;
CREATE TABLE us_states AS TABLE us_counties;
CREATE TABLE us_zipcodes AS TABLE us_counties;
CREATE TABLE us_coastline AS TABLE us_counties;
CREATE TABLE us_ca_elementary_school_districts AS TABLE us_counties;
CREATE TABLE us_ca_secondary_school_districts AS TABLE us_counties;
CREATE TABLE us_ca_unified_school_districts AS TABLE us_counties;
CREATE TABLE countries AS SELECT 'USA'::text AS adm0_a3, geom FROM us_counties;
SQL
    PYTHONDONTWRITEBYTECODE=1 python3 - "$root/data" "$database" "$stage" <<'PY'
import gzip
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, sys.argv[1])
import refresh

refresh.PSQL.extend(("-d", sys.argv[2]))
with tempfile.TemporaryDirectory() as directory:
    stations = Path(directory) / "ghcnd-stations.txt"
    stations.write_text(
        "US000000001  39.5000  -98.5000  100.0 KS FIXTURE 5.2 NNW\n"
        "US000000002  39.5000  -98.4000  100.0 KS FIXTURE\n"
        "CA000000001  50.0000  -98.5000  100.0 MB OTHER\n"
    )
    refresh.load_stations(refresh.SYSTEM_RUNTIME, stations, sys.argv[3])
    archive = Path(directory) / "weather.csv.gz"
    for year, date in ((2025, "20251231"), (2026, "20260101")):
        with gzip.open(archive, "wt") as output:
            output.write(
                f"US000000001,{date},TMIN,20,,,S,\n"
                f"US000000001,{date},TMAX,200,,,S,\n"
                f"US000000001,{date},TMAX,999,,X,S,\n"
                f"US000000002,{date},TAVG,100,,,S,\n"
                f"CA000000001,{date},TMAX,220,,,S,\n"
            )
        refresh.load_year(refresh.SYSTEM_RUNTIME, archive, year, sys.argv[3])
PY
    local station_query="SELECT station_id, latitude, longitude, elevation, state, location_description, distance, direction
        FROM $stage.weather_stations ORDER BY station_id"
    test "$(run_psql -d "$database" -Atq -c "$station_query")" = \
        $'US000000001|39.5|-98.5|100|KS|FIXTURE|5.2|NNW\nUS000000002|39.5|-98.4|100|KS|FIXTURE||'
    run_psql -d "$database" -v "stage=$stage" -f - < "$root/data/sql/refresh_layers.sql"
    run_psql -d "$database" -1 -v "stage=$stage" -v tiger_year=2026 -v 'receipt={}' -f - \
        < <(cat "$root/data/sql/refresh_publish.sql" "$root/data/sql/get_ws_days_by_temp_observations_range.sql")
    local expected='4|2025-12-31|2026-01-01|2|200'
    local query='SELECT temperature_rows, observation_start, observation_end, weather_areas,
                    (SELECT max(tmax) FROM public.temperature_observations_by_year) FROM public.map_refresh_status'
    local result
    result=$(run_psql -d "$database" -Atq -c "$query")
    if [[ "$result" != "$expected" ]]; then
        printf 'Expected %s, got %s\n' "$expected" "$result" >&2
        return 1
    fi
    run_psql -d "$database" -c "CREATE TABLE $stage.temperature_observations_by_year
       AS TABLE public.temperature_observations_by_year"
    run_psql -d "$database" -c "CREATE TABLE $stage.temperature_weather_stations_areas AS TABLE public.temperature_weather_stations_areas;
       CREATE TABLE $stage.us_counties AS TABLE public.us_counties"
    expect_failure run_psql -d "$database" -1 -v "stage=$stage" -v tiger_year=2026 -v 'receipt={}' -f - \
        < "$root/data/sql/refresh_publish.sql"
    test "$(run_psql -d "$database" -Atq -c "$query")" = "$expected"

    # Complete the second release and check that it can replace the existing tables.
    local table
    for table in weather_stations countries us_states us_zipcodes us_coastline \
        us_ca_elementary_school_districts us_ca_secondary_school_districts us_ca_unified_school_districts; do
        run_psql -d "$database" -c "CREATE TABLE $stage.$table AS TABLE public.$table"
    done
    run_psql -d "$database" -c "DROP TABLE $stage.temperature_weather_stations_areas;
        UPDATE $stage.temperature_observations_by_year SET observation_date = '2026-01-02'
        WHERE observation_date = '2026-01-01'"
    run_psql -d "$database" -v "stage=$stage" -f - < "$root/data/sql/refresh_layers.sql"
    run_psql -d "$database" -1 -v "stage=$stage" -v tiger_year=2026 -v 'receipt={}' -f - \
        < <(cat "$root/data/sql/refresh_publish.sql" "$root/data/sql/get_ws_days_by_temp_observations_range.sql")
    test "$(run_psql -d "$database" -Atq -c "$query")" = '4|2025-12-31|2026-01-02|2|200'
}
