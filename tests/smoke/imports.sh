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

    printf 'Checking duplicate sales records, ZIP geometry, and invalid-rate rollback.\n'
    cp -- "$fixtures/sales.csv" "$tax_dir/sales.csv"
    bash "$loaders/upload_sales_taxes.sh"
    sed 's/0\.08/invalid/' "$fixtures/sales.csv" > "$tax_dir/sales.csv"
    expect_failure bash "$loaders/upload_sales_taxes.sh"
    assert_sql 'SELECT zipcode, tax_region_name, estimated_combined_rate, ST_IsValid(geom) FROM sales_taxes' \
        '00001|Fixtureville, County|0.08|t'
}
