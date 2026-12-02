#!/bin/bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/common.sh"

stations_file="$DATA_DIR/src/ghcnd-stations.txt"
check_file_exists "$stations_file"
stations_csv=$(mktemp)
trap 'rm -- "$stations_csv"' EXIT
python3 "$script_dir/parse_stations.py" "$stations_file" "$stations_csv"
if [[ ! -s "$stations_csv" ]]; then
    printf 'No US weather stations found in %s\n' "$stations_file" >&2
    exit 1
fi

run_psql --single-transaction \
    -c 'DROP TABLE IF EXISTS weather_stations;
        CREATE TABLE weather_stations (
            station_id varchar(11) COLLATE "C" PRIMARY KEY,
            latitude double precision,
            longitude double precision,
            elevation double precision,
            state text,
            location_description text,
            distance double precision,
            direction text,
            geom geometry(Point, 4326)
        );' \
    -c '\copy weather_stations (station_id, latitude, longitude, elevation, state, location_description, distance, direction) FROM STDIN WITH (FORMAT csv)' \
    -c 'UPDATE weather_stations SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326);
        CREATE INDEX idx_weather_stations_geom ON weather_stations USING GIST (geom);
        ANALYZE weather_stations;' < "$stations_csv"
