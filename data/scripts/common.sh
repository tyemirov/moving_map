#!/bin/bash
set -euo pipefail

moving_map_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
DATA_DIR="${MOVING_MAP_DATA:-$moving_map_root/data}"

check_file_exists() {
    if [[ ! -f "$1" ]]; then
        printf 'Required file is missing: %s\n' "$1" >&2
        exit 1
    fi
}

check_folder_exists() {
    if [[ ! -d "$1" ]]; then
        printf 'Required directory is missing: %s\n' "$1" >&2
        exit 1
    fi
}

time_cmd() {
    local start=$SECONDS
    "$@"
    printf 'Duration: %s seconds\n' "$((SECONDS - start))"
}

run_psql() {
    bash "$moving_map_root/images/compose.sh" exec -T timescale sh -c '
        exec psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"
    ' psql "$@"
}

execute_sql() {
    run_psql -c "$1"
}

load_weather_file() {
    local file="$1"
    local columns="$2"
    local fields="$3"
    gzip -cd -- "$file" |
        awk -F, 'tolower(substr($1, 1, 2)) == "us"' |
        cut -d, -f"$fields" |
        run_psql -c "\\copy $columns FROM STDIN WITH (FORMAT csv)"
}
