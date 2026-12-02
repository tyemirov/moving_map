#!/bin/bash

# Source the shared functions and variables
# Adjust the path to common.sh based on your directory structure
source "$(dirname "$0")/common.sh"

# override .env file location
ENV_FILE="../../.timescale.env"
check_file_exists "$ENV_FILE"

# Define variables
DATA_FOLDER=$(realpath "../src") # Absolute path to data folder
STAGING_TABLE="weather_observations_staging"
MAIN_TABLE="weather_observations"

# Check if the data folder exists
check_folder_exists "$DATA_FOLDER"

# SQL statements stored as variables

# Step 1: Create Staging Table if it doesn't exist
RECREATE_STAGING_TABLE_SQL=$(
    cat <<EOF
DROP TABLE IF EXISTS $STAGING_TABLE;
CREATE UNLOGGED TABLE $STAGING_TABLE (
    station_id TEXT,
    observation_date DATE,
    observation_type TEXT,
    value INTEGER,
    observation_time TEXT
);
EOF
)

# Step 2: Create Main Table if it doesn't exist and convert to hypertable
RECREATE_MAIN_TABLE_SQL=$(
    cat <<EOF
DROP TABLE IF EXISTS $MAIN_TABLE CASCADE;

CREATE TABLE $MAIN_TABLE (
    station_id TEXT,
    observation_timestamp TIMESTAMPTZ,
    observation_type TEXT,
    value INTEGER,
    year INTEGER,
    PRIMARY KEY (station_id, observation_timestamp, observation_type, value, year)
);

-- Convert the main table to a hypertable
SELECT create_hypertable('$MAIN_TABLE', 'observation_timestamp', 'year', number_partitions => 12, if_not_exists => TRUE);

-- Set appropriate chunk time interval (e.g., monthly)
SELECT set_chunk_time_interval('$MAIN_TABLE', INTERVAL '1 month');
EOF
)

# Upsert SQL statement
UPSERT_SQL=$(
    cat <<EOF
INSERT INTO $MAIN_TABLE (station_id, observation_timestamp, observation_type, value, year)
SELECT
    station_id,
    TO_TIMESTAMP(CONCAT(observation_date, ' ',
        CASE
            WHEN observation_time = '2400' THEN '00:00'
            ELSE SUBSTRING(LPAD(observation_time, 4, '0') FROM 1 FOR 2) || ':' || SUBSTRING(LPAD(observation_time, 4, '0') FROM 3 FOR 2)
        END), 'YYYY-MM-DD HH24:MI') AT TIME ZONE 'UTC' AS observation_timestamp,
    observation_type,
    value,
    EXTRACT(YEAR FROM observation_date)::INTEGER as year
FROM $STAGING_TABLE
EOF
)

# Upsert SQL statement
# UPSERT_SQL=$(
#     cat <<EOF
# INSERT INTO $MAIN_TABLE (station_id, observation_date, observation_type, value, year, time_of_observation)
# SELECT
#     station_id,
#     observation_date,
#     observation_type,
#     value,
#     EXTRACT(YEAR FROM observation_date)::INTEGER as year,
#     CASE
#         WHEN time_of_observation = '2400' THEN '00:00:00'::TIME
#         ELSE TO_TIMESTAMP(LPAD(time_of_observation, 4, '0'), 'HH24MI')::TIME
#     END AS observation_time
# FROM $STAGING_TABLE
# ON CONFLICT (station_id, observation_date, observation_type, value)
# DO UPDATE SET
#     observation_time = EXCLUDED.observation_time;
# EOF
# )

CREATE_INDICES=$( cat <<EOF
-- Create indexes to optimize query performance
CREATE INDEX idx_${MAIN_TABLE}_composite
    ON $MAIN_TABLE (observation_type, value, observation_timestamp, station_id, year);

CREATE INDEX idx_${MAIN_TABLE}_brin_composite
    ON $MAIN_TABLE USING brin (observation_type, value, observation_timestamp, station_id, year);

CREATE INDEX idx_${MAIN_TABLE}_type_time_station
    ON $MAIN_TABLE (observation_type, observation_timestamp, station_id);

CREATE INDEX idx_${MAIN_TABLE}_station_id
    ON $MAIN_TABLE (station_id);

CREATE INDEX idx_${MAIN_TABLE}_observation_time
    ON $MAIN_TABLE (observation_timestamp);

CREATE INDEX idx_${MAIN_TABLE}_station_obstype_value_time
    ON $MAIN_TABLE (station_id, observation_type, value, observation_timestamp);
EOF
)

load_data_files() {
    for gz_file in "$DATA_FOLDER"/*.csv.gz; do
        check_file_exists "$gz_file"
        local year=$(basename "$gz_file" .csv.gz)

        # Step 3a: Load data into staging table using COPY
        echo "Loading data from $gz_file into staging table..."

        time_cmd docker run --rm \
            --env-file "$ENV_FILE" \
            -e STAGING_TABLE="$STAGING_TABLE" \
            -e gz_file="$gz_file" \
            -e host_ip="$host_ip" \
            -v "$DATA_FOLDER":/data \
            "$DOCKER_IMAGE" \
            sh -c 'gunzip -c /data/$(basename "$gz_file") | grep -i "^us" | cut -d"," -f1-4,8 | PGPASSWORD=$POSTGRES_PASSWORD psql -h $host_ip -p $POSTGRES_PORT -U $POSTGRES_USER -d $POSTGRES_DB -c "\copy $STAGING_TABLE FROM STDIN WITH (FORMAT csv)"'

        echo "Data from $gz_file loaded into staging table."
    done
}

# Step 1: Create Staging Table if it doesn't exist
echo "Recreating staging table ..."
# time_cmd execute_sql "$RECREATE_STAGING_TABLE_SQL"
echo -e "Staging table '$STAGING_TABLE' is ready.\n"

# Step 2: Create Main Hypertable if it doesn't exist
echo "Recreating main hypertable ..."
# time_cmd execute_sql "$RECREATE_MAIN_TABLE_SQL"
echo -e "Main hypertable '$MAIN_TABLE' is ready.\n"

# Step 3: Load All Data into Staging Table
echo "Loading all data into staging table..."
# load_data_files
echo "All files have been loaded into the staging table."

# Step 4: Perform Upsert from Staging Table to Main Table
echo "Performing upsert into main table..."
time_cmd execute_sql "$UPSERT_SQL"
echo -e "Upsert completed.\n"

# Step 5: Create Indexes on the Main Hypertable
echo "Creating indexes on the main hypertable..."
time_cmd execute_sql "$CREATE_INDICES"
echo -e "Indexes created successfully.\n"

# Step 6: Truncate Staging Table for Next Batch (Optional)
echo "Truncating staging table..."
time_cmd execute_sql "TRUNCATE TABLE $STAGING_TABLE;"
echo -e "Staging table truncated.\n"

# Step 7: Analyze the New Table
echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $MAIN_TABLE;"
echo "Table has been analyzed and vacuumed."

echo "All data has been processed and upserted successfully."
echo -e "-------------------------------------------\n"
