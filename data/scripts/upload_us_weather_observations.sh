#!/bin/bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/common.sh"

check_folder_exists "$DATA_DIR/src"
shopt -s nullglob
input_files=("$DATA_DIR/src"/*.csv.gz)
if (( ${#input_files[@]} == 0 )); then
    printf 'No yearly weather archives found in %s\n' "$DATA_DIR/src" >&2
    exit 1
fi

partition_commands=()
for archive in "${input_files[@]}"; do
    year=$(basename "$archive" .csv.gz)
    if [[ ! "$year" =~ ^[1-9][0-9]{3}$ ]]; then
        printf 'Expected a four-digit year in %s\n' "$archive" >&2
        exit 1
    fi
    partition_commands+=(-c "CREATE TABLE weather_observations_p$year PARTITION OF weather_observations
        FOR VALUES FROM ('$year-01-01') TO ('$((year + 1))-01-01');")
done

staging_table="weather_observations_import_$BASHPID"
execute_sql "CREATE UNLOGGED TABLE $staging_table (
    station_id text, observation_date date, observation_type text, value integer,
    flag text, time_of_observation text, load_order bigint GENERATED ALWAYS AS IDENTITY
);"
trap 'execute_sql "DROP TABLE IF EXISTS $staging_table;" >/dev/null || true' EXIT
for archive in "${input_files[@]}"; do
    load_weather_file "$archive" "$staging_table (station_id, observation_date, observation_type, value, flag, time_of_observation)" '1-4,7,8'
done
if [[ $(run_psql -Atc "SELECT EXISTS (SELECT FROM $staging_table)") != t ]]; then
    printf 'No US weather observations found in %s\n' "$DATA_DIR/src" >&2
    exit 1
fi

run_psql --single-transaction -c '
    DROP TABLE IF EXISTS weather_observations;
    CREATE TABLE weather_observations (
        station_id varchar(11) COLLATE "C", observation_date date, observation_type text,
        value integer, flag text, time_of_observation time,
        PRIMARY KEY (station_id, observation_date, observation_type, value)
    ) PARTITION BY RANGE (observation_date);
' "${partition_commands[@]}" -c "
    INSERT INTO weather_observations (station_id, observation_date, observation_type, value, flag, time_of_observation)
    SELECT DISTINCT ON (station_id, observation_date, observation_type, value)
        station_id, observation_date, observation_type, value, flag,
        CASE WHEN time_of_observation = '2400' THEN TIME '00:00'
             ELSE to_timestamp(lpad(time_of_observation, 4, '0'), 'HH24MI')::time END
    FROM $staging_table
    ORDER BY station_id, observation_date, observation_type, value, load_order DESC;
    CREATE INDEX idx_weather_observations_observation_type_date_value_station
        ON weather_observations (observation_type, observation_date, value, station_id);
    CREATE INDEX idx_weather_observations_station_id ON weather_observations (station_id);
    CREATE INDEX idx_weather_observations_observation_date ON weather_observations (observation_date);
    ANALYZE weather_observations;
"
