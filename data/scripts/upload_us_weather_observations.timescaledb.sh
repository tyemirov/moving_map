#!/bin/bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/common.sh"

if [[ $# == 1 && "$1" == --resume ]]; then
    staging_table=weather_observations_staging
    finish_import="TRUNCATE TABLE $staging_table;"
elif [[ $# == 0 ]]; then
    check_folder_exists "$DATA_DIR/src"
    shopt -s nullglob
    input_files=("$DATA_DIR/src"/*.csv.gz)
    if (( ${#input_files[@]} == 0 )); then
        printf 'No yearly weather archives found in %s\n' "$DATA_DIR/src" >&2
        exit 1
    fi
    staging_table="weather_observations_import_$BASHPID"
    execute_sql "CREATE UNLOGGED TABLE $staging_table (
        station_id text, observation_date date, observation_type text, value integer, observation_time text
    );"
    trap 'execute_sql "DROP TABLE IF EXISTS $staging_table;" >/dev/null || true' EXIT
    for archive in "${input_files[@]}"; do
        load_weather_file "$archive" "$staging_table" '1-4,8'
    done
    finish_import=''
else
    printf 'Usage: %s [--resume]\n' "$0" >&2
    exit 2
fi

run_psql --single-transaction -c "
    CREATE EXTENSION IF NOT EXISTS timescaledb;
    CREATE TABLE IF NOT EXISTS weather_observations (
        station_id text, observation_timestamp timestamptz, observation_type text,
        value integer, year integer,
        PRIMARY KEY (station_id, observation_timestamp, observation_type, value, year)
    );
    SELECT create_hypertable('weather_observations', 'observation_timestamp', 'year', number_partitions => 12,
        chunk_time_interval => INTERVAL '1 month', if_not_exists => true);
    INSERT INTO weather_observations (station_id, observation_timestamp, observation_type, value, year)
    SELECT station_id,
        (observation_date + CASE WHEN observation_time IS NULL OR observation_time = '2400'
            THEN TIME '00:00' ELSE to_timestamp(lpad(observation_time, 4, '0'), 'HH24MI')::time END) AT TIME ZONE 'UTC',
        observation_type, value, EXTRACT(YEAR FROM observation_date)::integer
    FROM $staging_table
    ON CONFLICT DO NOTHING;
    CREATE INDEX IF NOT EXISTS idx_weather_observations_composite
        ON weather_observations (observation_type, value, observation_timestamp, station_id, year);
    CREATE INDEX IF NOT EXISTS idx_weather_observations_station_id ON weather_observations (station_id);
    $finish_import
    ANALYZE weather_observations;
"
