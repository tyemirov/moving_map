#!/bin/bash

# Source the shared functions and variables
# Adjust the path to common.sh based on your directory structure
source "$(dirname "$0")/common.sh"

# override .env file location
ENV_FILE="../../.postgis-timescale.env"
check_file_exists "$ENV_FILE"

# Define variables
DATA_FOLDER=$(realpath "../src")  # Absolute path to data folder
STATIONS_FILE="$DATA_FOLDER/ghcnd-stations.txt"
PYTHON_DOCKER_IMAGE="python:3.9-alpine"  # Use the official Python Docker image
TABLE_NAME=weather_stations

# SQL statements stored as variables
RECREATE_TABLE_SQL=$(cat <<EOF
DROP TABLE IF EXISTS $TABLE_NAME;
CREATE TABLE $TABLE_NAME (
    station_id TEXT PRIMARY KEY,
    latitude FLOAT,
    longitude FLOAT,
    elevation FLOAT,
    state TEXT,
    location_description TEXT,
    distance FLOAT,
    direction TEXT,
    geom GEOMETRY(Point, 4326)
)
;
EOF
)

INDEX_NAME="idx_${TABLE_NAME}_geom"

RECREATE_INDEX_SQL=$(cat <<EOF
DROP INDEX IF EXISTS $INDEX_NAME;
CREATE INDEX $INDEX_NAME ON $TABLE_NAME USING GIST (geom)
;
EOF
)

UPDATE_GEOM_SQL="
UPDATE $TABLE_NAME SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326) WHERE geom IS NULL;
"

check_file_exists "$STATIONS_FILE"

# Step 1: Create Main Table if it doesn't exist
echo "Creating main table if not exists..."
time_cmd execute_sql "$RECREATE_TABLE_SQL"
echo "Main table 'weather_stations' is ready."

# Step 1a: Create Index on geom column
echo "Creating index on geom column..."
time_cmd execute_sql "$RECREATE_INDEX_SQL"
echo "Index 'idx_weather_stations_geom' is ready."

# Step 2: Run the Python script inside Docker to parse the stations file
echo "Running Python script inside Docker to parse the stations file..."
time_cmd docker run --rm \
    -v "$DATA_FOLDER":/data \
    -v "$(pwd)/parse_stations.py":/parse_stations.py \
    $PYTHON_DOCKER_IMAGE \
    sh -c 'python /parse_stations.py /data/ghcnd-stations.txt /data/ghcnd-stations.csv'
echo "CSV file generated at /data/ghcnd-stations.csv"

# Step 3: Load data into the database using COPY
echo "Loading data into the database..."
time_cmd docker run --rm \
    --env-file "$ENV_FILE" \
    -e host_ip="$host_ip" \
    -e TABLE_NAME=$TABLE_NAME \
    -v "$DATA_FOLDER":/data \
    $DOCKER_IMAGE \
    sh -c 'PGPASSWORD=$POSTGRES_PASSWORD psql -h $host_ip -p $POSTGRES_PORT -U $POSTGRES_USER -d $POSTGRES_DB -c "\copy $TABLE_NAME (station_id, latitude, longitude, elevation, state, location_description, distance, direction) FROM /data/ghcnd-stations.csv WITH (FORMAT csv)"'
echo "Data loaded into the database."

# Step 4: Update the geom column
echo "Updating geom column..."
execute_sql "$UPDATE_GEOM_SQL"
echo "Geom column updated."

echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $TABLE_NAME;"
echo "Table has been amalyzed and vacuumed"

echo "All steps completed successfully."
echo "-------------------------------------------"
