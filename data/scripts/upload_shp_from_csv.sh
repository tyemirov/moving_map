#!/bin/bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/common.sh"

if ! command -v shp2pgsql >/dev/null; then
    printf 'Install the PostGIS command-line tools to run the shapefile loader.\n' >&2
    exit 1
fi

csv_file=${1:-"$script_dir/input_files.csv"}
check_file_exists "$csv_file"
scratch=$(mktemp -d)
trap 'rm --recursive --one-file-system -- "$scratch"' EXIT

tail -n +2 "$csv_file" | while IFS=, read -r zip_file table_name; do
    if [[ "$zip_file" != /* ]]; then
        zip_file="$DATA_DIR/${zip_file#../}"
    fi
    table_name=${table_name%$'\r'}
    if [[ ! "$table_name" =~ ^[a-z_][a-z0-9_]*$ ]]; then
        printf 'Invalid PostGIS table name: %s\n' "$table_name" >&2
        exit 1
    fi

    check_file_exists "$zip_file"
    extract_dir="$scratch/$table_name"
    mkdir "$extract_dir"
    unzip -q "$zip_file" -d "$extract_dir"
    shapefile="$extract_dir/$(basename "$zip_file" .zip).shp"
    check_file_exists "$shapefile"

    shp2pgsql -c -D -I -s 4326 "$shapefile" "$table_name" |
        sed -e '/^BEGIN;$/d' -e '/^COMMIT;$/d' > "$scratch/load.sql"
    run_psql --single-transaction -c "DROP TABLE IF EXISTS $table_name;" -f - < "$scratch/load.sql"
    execute_sql "ANALYZE $table_name;"
done
