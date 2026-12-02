#!/bin/bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/common.sh"

input_file=${1:-"$DATA_DIR/src/ZIP_Locale_Detail.xls"}
if [[ $# == 0 && ! -f "$input_file" ]]; then
    input_file="$DATA_DIR/us_zip_codes.csv"
fi
check_file_exists "$input_file"

csv_file="$input_file"
if [[ "$input_file" == *.xls ]]; then
    csv_file=$(mktemp)
    trap 'rm -- "$csv_file"' EXIT
    python3 "$script_dir/convert_xls_to_csv.py" "$input_file" "$csv_file"
fi

run_psql --single-transaction \
    -c 'DROP TABLE IF EXISTS us_zip_codes_data;
        CREATE TABLE us_zip_codes_data (
            id serial PRIMARY KEY,
            area_name text, area_code text, district_name text, district_no text,
            delivery_zipcode text, locale_name text, physical_delv_addr text,
            physical_city text, physical_state text, physical_zip text, physical_zip4 text
        );' \
    -c '\copy us_zip_codes_data (area_name, area_code, district_name, district_no, delivery_zipcode, locale_name, physical_delv_addr, physical_city, physical_state, physical_zip, physical_zip4) FROM STDIN WITH (FORMAT csv, HEADER true)' \
    -c 'DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM us_zip_codes_data) THEN
                RAISE EXCEPTION USING MESSAGE = $message$No ZIP code records found$message$;
            END IF;
        END $$;
        ANALYZE us_zip_codes_data;' < "$csv_file"
