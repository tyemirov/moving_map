#!/bin/bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/common.sh"

tax_dir="$DATA_DIR/src/TAXRATES_ZIP5"
check_folder_exists "$tax_dir"
shopt -s nullglob
inputs=("$tax_dir"/*.csv)
if (( ${#inputs[@]} == 0 )); then
    printf 'No tax CSV files found in %s\n' "$tax_dir" >&2
    exit 1
fi

import_file=$(mktemp)
trap 'rm -- "$import_file"' EXIT
python3 - "${inputs[@]}" > "$import_file" <<'PY'
import csv
import sys

writer = csv.writer(sys.stdout)
for path in sys.argv[1:]:
    with open(path, encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        if next(reader, None) != [
            "State", "ZipCode", "TaxRegionName", "EstimatedCombinedRate", "StateRate",
            "EstimatedCountyRate", "EstimatedCityRate", "EstimatedSpecialRate", "RiskLevel",
        ]:
            raise SystemExit(f"Unexpected tax CSV header in {path}")
        writer.writerows(reader)
PY

if [[ ! -s "$import_file" ]]; then
    printf 'No tax records found in %s\n' "$tax_dir" >&2
    exit 1
fi

columns='state, zipcode, tax_region_name, estimated_combined_rate, state_rate, estimated_county_rate, estimated_city_rate, estimated_special_rate, risk_level'
run_psql --single-transaction \
    -c 'DROP TABLE IF EXISTS sales_taxes;
        CREATE TABLE sales_taxes (
            id serial PRIMARY KEY, state text NOT NULL, zipcode text NOT NULL,
            tax_region_name text, estimated_combined_rate double precision, state_rate double precision,
            estimated_county_rate double precision, estimated_city_rate double precision,
            estimated_special_rate double precision, risk_level integer, geom geometry(MultiPolygon, 4326),
            UNIQUE (zipcode, tax_region_name)
        );' \
    -c "CREATE TEMP TABLE sales_tax_import AS SELECT $columns FROM sales_taxes WITH NO DATA;
        ALTER TABLE sales_tax_import ADD COLUMN load_order bigint GENERATED ALWAYS AS IDENTITY;" \
    -c "\copy sales_tax_import ($columns) FROM STDIN WITH (FORMAT csv)" \
    -c "INSERT INTO sales_taxes ($columns)
        SELECT DISTINCT ON (zipcode, tax_region_name) $columns
        FROM sales_tax_import
        ORDER BY zipcode, tax_region_name, load_order DESC;
        UPDATE sales_taxes SET geom = us_zipcodes.geom FROM us_zipcodes
        WHERE sales_taxes.zipcode = us_zipcodes.zcta5ce20;
        CREATE INDEX idx_sales_taxes_zipcode ON sales_taxes (zipcode);
        CREATE INDEX idx_sales_taxes_tax_region_name ON sales_taxes (tax_region_name);
        CREATE INDEX idx_sales_taxes_geom ON sales_taxes USING GIST (geom);
        ANALYZE sales_taxes;" < "$import_file"
