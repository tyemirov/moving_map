#!/usr/bin/env bash

assert_sql() {
    local actual
    actual=$(run_psql -Atq -c "$1")
    if [[ "$actual" != "$2" ]]; then
        printf 'Expected %s, got %s for %s\n' "$2" "$actual" "$1" >&2
        exit 1
    fi
}

expect_failure() {
    if "$@"; then
        printf 'Expected failure for %s\n' "$*" >&2
        exit 1
    fi
}

check_imports() {
    local fixtures=$1 loaders=$2 source_dir="$DATA_DIR/src"
    local tax_dir="$source_dir/TAXRATES_ZIP5"
    mkdir -p -- "$tax_dir"

    printf 'Checking valid ZIP data and rollback on empty input.\n'
    bash "$loaders/upload_us_zip_codes_data.sh" "$fixtures/zip.csv"
    head -n 1 "$fixtures/zip.csv" > "$source_dir/empty-zip.csv"
    expect_failure bash "$loaders/upload_us_zip_codes_data.sh" "$source_dir/empty-zip.csv"
    assert_sql 'SELECT delivery_zipcode FROM us_zip_codes_data' '00001'

    printf 'Checking the station geometry and preservation on empty input.\n'
    printf '%-11s %8.4f %9.4f %6.1f %-2s %s\n' \
        US000000001 39.5 -98.5 100 KS 'Fixture Station' \
        CA000000001 50.0 -98.5 100 MB 'Other Station' > "$source_dir/ghcnd-stations.txt"
    bash "$loaders/upload_us_weather_stations.sh"
    : > "$source_dir/ghcnd-stations.txt"
    expect_failure bash "$loaders/upload_us_weather_stations.sh"
    assert_sql 'SELECT station_id, ST_AsText(geom) FROM weather_stations' 'US000000001|POINT(-98.5 39.5)'

    printf 'Checking duplicate sales records, ZIP geometry, and invalid-rate rollback.\n'
    cp -- "$fixtures/sales.csv" "$tax_dir/sales.csv"
    bash "$loaders/upload_sales_taxes.sh"
    sed 's/0\.08/invalid/' "$fixtures/sales.csv" > "$tax_dir/sales.csv"
    expect_failure bash "$loaders/upload_sales_taxes.sh"
    assert_sql 'SELECT zipcode, tax_region_name, estimated_combined_rate, ST_IsValid(geom) FROM sales_taxes' \
        '00001|Fixtureville, County|0.08|t'

    printf 'Checking the partitioned weather importer and malformed-input rollback.\n'
    gzip -c -- "$fixtures/weather.csv" > "$source_dir/2024.csv.gz"
    bash "$loaders/upload_us_weather_observations.sh"
    printf 'US000000001,20240101,TMAX,invalid,,,S,2400\n' | gzip > "$source_dir/2024.csv.gz"
    expect_failure bash "$loaders/upload_us_weather_observations.sh"
    assert_sql "SELECT station_id, value, time_of_observation FROM weather_observations ORDER BY observation_date" \
        $'US000000001|250|00:00:00\nUS000000001|100|01:30:00'

    printf 'Checking repeatable Timescale imports and staging resume.\n'
    run_psql -c 'DROP TABLE weather_observations'
    gzip -c -- "$fixtures/weather.csv" > "$source_dir/2024.csv.gz"
    bash "$loaders/upload_us_weather_observations.timescaledb.sh"
    bash "$loaders/upload_us_weather_observations.timescaledb.sh"
    assert_sql 'SELECT count(*) FROM weather_observations' '2'
    run_psql -c "
        CREATE TABLE weather_observations_staging (
            station_id text, observation_date date, observation_type text, value integer, observation_time text
        );
        INSERT INTO weather_observations_staging VALUES ('US000000001', '2024-01-03', 'TMAX', 270, '2400');
    "
    bash "$loaders/upload_us_weather_observations.timescaledb.sh" --resume
    assert_sql 'SELECT count(*) FROM weather_observations_staging' '0'
    assert_sql "SELECT value, observation_timestamp AT TIME ZONE 'UTC' FROM weather_observations ORDER BY observation_timestamp" \
        $'250|2024-01-01 00:00:00\n100|2024-01-02 01:30:00\n270|2024-01-03 00:00:00'
}
