#!/bin/bash

# Source the shared functions and variables
# Adjust the path to common.sh based on your directory structure
source "$(dirname "$0")/common.sh"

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
    flag TEXT,
    time_of_observation TEXT
);
EOF
)

# Step 2: Create Main Table as Partitioned Table if it doesn't exist
RECREATE_MAIN_TABLE_SQL=$(
    cat <<EOF
DROP TABLE IF EXISTS $MAIN_TABLE CASCADE;

CREATE TABLE IF NOT EXISTS $MAIN_TABLE (
    station_id TEXT,
    observation_date DATE,
    observation_type TEXT,
    value INTEGER,
    flag TEXT,
    time_of_observation TIME,
    PRIMARY KEY (station_id, observation_date, observation_type, value)
) PARTITION BY RANGE (observation_date);

ALTER TABLE $MAIN_TABLE
ALTER COLUMN station_id TYPE character varying(11) COLLATE "C"
;
EOF
)

# Upsert SQL statement
UPSERT_SQL=$(
    cat <<EOF
INSERT INTO $MAIN_TABLE (station_id, observation_date, observation_type, value, flag, time_of_observation)
SELECT station_id,
    observation_date,
    observation_type,
    value,
    flag,
    CASE
        WHEN time_of_observation = '2400' THEN '00:00:00'::TIME
        ELSE TO_TIMESTAMP(LPAD(time_of_observation, 4, '0'), 'HH24MI')::TIME
    END AS time_of_observation
FROM $STAGING_TABLE
ON CONFLICT (station_id, observation_date, observation_type, value)
DO UPDATE SET
    flag = EXCLUDED.flag,
    time_of_observation = EXCLUDED.time_of_observation
;
EOF
)

CREATE_INDICES=$( cat <<EOF
CREATE INDEX idx_${MAIN_TABLE}_filter ON $MAIN_TABLE (observation_type, observation_date, value, station_id);
EOF
)

CREATE_INDICES=$( cat <<EOF
-- Create indexes to optimize query performance
CREATE INDEX idx_${MAIN_TABLE}_observation_type_date_value_station
    ON $MAIN_TABLE (observation_type, observation_date, value, station_id);

CREATE INDEX idx_${MAIN_TABLE}_station_id
    ON $MAIN_TABLE (station_id);

CREATE INDEX idx_${MAIN_TABLE}_observation_date
    ON $MAIN_TABLE (observation_date);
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
            sh -c 'gunzip -c /data/$(basename "$gz_file") | grep -i "^us" | cut -d"," -f1-4,7,8 | PGPASSWORD=$POSTGRES_PASSWORD psql -h $host_ip -p $POSTGRES_PORT -U $POSTGRES_USER -d $POSTGRES_DB -c "\copy $STAGING_TABLE FROM STDIN WITH (FORMAT csv)"'

        echo "Data from $gz_file loaded into staging table."

        time_cmd create_partition "$year"
    done
}

# Function to create a partition for a given year
create_partition() {
    local year=$1
    local next_year=$((year + 1))
    local partition_table="${MAIN_TABLE}_p${year}"
    local index_name="idx_${partition_table}_station_id_observation_type_value"

    echo "Recreating partition table for year $year: $partition_table"

    RECREATE_PARTITION_SQL="
    DROP TABLE IF EXISTS $partition_table;
    CREATE TABLE $partition_table PARTITION OF $MAIN_TABLE
    FOR VALUES FROM ('$year-01-01') TO ('$next_year-01-01');"

    time_cmd execute_sql "$RECREATE_PARTITION_SQL"

    # Since PRIMARY KEY is already defined, additional indexes may not be necessary
    # Uncomment below lines if you need additional indexes

    RECREATE_INDEX_SQL="
        DROP INDEX IF EXISTS $index_name;
        CREATE INDEX $index_name
        ON $partition_table (station_id, observation_date, observation_type, value);"

    time_cmd execute_sql "$RECREATE_INDEX_SQL"
    echo "Partition $partition_table recreated."
}

# Step 1: Create Staging Table if it doesn't exist
echo "Recreating staging table ..."
time_cmd execute_sql "$RECREATE_STAGING_TABLE_SQL"
echo -e "Staging table '$STAGING_TABLE' is ready.\n"

# Step 2: Create Main Partitioned Table if it doesn't exist
echo "Recreating main partitioned table ..."
time_cmd execute_sql "$RECREATE_MAIN_TABLE_SQL"
echo -e "Main partitioned table '$MAIN_TABLE' is ready.\n"

# Step 3: Load All Data into Staging Table
echo "Loading all data into staging table..."
load_data_files
echo "All files have been loaded into the staging table."

# Step 5: Perform Upsert from Staging Table to Main Table
echo "Performing upsert into main table..."
time_cmd execute_sql "$UPSERT_SQL"
echo -e "Upsert completed.\n"

echo "Creating indices on the pivot table..."
time_cmd execute_sql "$CREATE_INDICES"
echo -e "Indices created successfully.\n"

# Step 6: Truncate Staging Table for Next Batch (Optional)
echo "Truncating staging table..."
time_cmd execute_sql "TRUNCATE TABLE $STAGING_TABLE;"
echo -e "Staging table truncated.\n"

echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $MAIN_TABLE;"
echo "Table has been amalyzed and vacuumed"

echo "All data has been processed and upserted successfully."
echo -e "-------------------------------------------\n"
