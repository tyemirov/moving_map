#!/bin/bash

# Source the shared functions and variables
# Adjust the path to common.sh based on your directory structure
source "$(dirname "$0")/common.sh"

# Define variables
DATA_FOLDER=$(realpath ..)  # Absolute path to data folder
ZIP_XLS_FILE="../src/ZIP_Locale_Detail.xls"
ZIP_CSV_FILE="/tmp/us_zip_codes.csv"
PYTHON_SCRIPT="convert_xls_to_csv.py"
PYTHON_DOCKER_IMAGE="python:3.9-alpine"  # Use the official Python Docker image
TABLE_NAME=us_zip_codes_data

check_folder_exists "$DATA_FOLDER"
check_file_exists "$ZIP_XLS_FILE"
check_file_exists "$PYTHON_SCRIPT"

# SQL statements stored as variables
CREATE_TABLE_SQL="
DROP TABLE IF EXISTS $TABLE_NAME;
CREATE TABLE IF NOT EXISTS $TABLE_NAME (
    id SERIAL PRIMARY KEY,
    area_name TEXT,
    area_code TEXT,
    district_name TEXT,
    district_no TEXT,
    delivery_zipcode TEXT,
    locale_name TEXT,
    physical_delv_addr TEXT,
    physical_city TEXT,
    physical_state TEXT,
    physical_zip TEXT,
    physical_zip4 TEXT
);
"

# Step 1: Convert XLS to CSV using Python script inside Docker
echo "Converting XLS to CSV..."
docker run --rm \
    -v "$(pwd)/$PYTHON_SCRIPT":/scripts/convert_xls_to_csv.py \
    -v "$DATA_FOLDER":/data \
    $PYTHON_DOCKER_IMAGE \
    sh -c "pip install pandas openpyxl xlrd && python /scripts/convert_xls_to_csv.py /data/src/ZIP_Locale_Detail.xls /data/us_zip_codes.csv"
echo "CSV file generated at '$ZIP_CSV_FILE'."


# Step 2: Drop ZIP Codes Table if it exist
echo "Creating table '$TABLE_NAME' if not exists..."
execute_sql "DROP TABLE IF EXISTS $TABLE_NAME"
echo "Table '$TABLE_NAME' is dropped."

# Step 2a: Create ZIP Codes Table if it doesn't exist
echo "Creating table '$TABLE_NAME' if not exists..."
execute_sql "$CREATE_TABLE_SQL"
echo "Table '$TABLE_NAME' is ready."

# Step 3: Load data into the database using COPY
echo "Loading data into the database..."
docker run --rm \
    --env-file "$ENV_FILE" \
    -e host_ip="$host_ip" \
    -e TABLE_NAME="$TABLE_NAME" \
    -v "$DATA_FOLDER":/data \
    $DOCKER_IMAGE \
    sh -c 'PGPASSWORD=$POSTGRES_PASSWORD psql -h $host_ip -p $POSTGRES_PORT -U $POSTGRES_USER -d $POSTGRES_DB -c "\copy $TABLE_NAME (area_name, area_code, district_name, district_no, delivery_zipcode, locale_name, physical_delv_addr, physical_city, physical_state, physical_zip, physical_zip4) FROM '/data/us_zip_codes.csv' WITH (FORMAT csv, HEADER true)"'
echo "Data loaded into the database."

echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $TABLE_NAME;"
echo "Table has been amalyzed and vacuumed"

echo "All steps completed successfully."
echo "-------------------------------------------"
