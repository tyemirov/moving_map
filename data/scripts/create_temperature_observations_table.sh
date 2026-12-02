#!/bin/bash

# Source the shared functions and variables
source "$(dirname "$0")/common.sh"

# override .env file location
ENV_FILE="../../.timescale.env"
check_file_exists "$ENV_FILE"

# Define variables
MAIN_TABLE="weather_observations"
TEMPERATURE_TABLE="temperature_observations_by_year"
CUTOFF_DATE="2023-12-31"

# Step 2: Create Main Table if it doesn't exist and convert to hypertable
RECREATE_TEMPERATURE_TABLE_SQL=$(
    cat <<EOF
DROP TABLE IF EXISTS $TEMPERATURE_TABLE CASCADE;

CREATE TABLE $TEMPERATURE_TABLE (
    observation_date DATE,  -- Daily bucket
    station_id text,
    observation_year INTEGER,
    tmax integer,
    tmin  integer,
    PRIMARY KEY (station_id, observation_date, observation_year)
);

-- Convert the main table to a hypertable
SELECT create_hypertable('$TEMPERATURE_TABLE', 'observation_date', 'observation_year', number_partitions => 12, if_not_exists => TRUE);

-- Set appropriate chunk time interval (e.g., monthly)
SELECT set_chunk_time_interval('$TEMPERATURE_TABLE', INTERVAL '1 year');
EOF
)

# Upsert SQL statement
UPSERT_SQL=$(
    cat <<EOF
INSERT INTO $TEMPERATURE_TABLE (observation_date, station_id, observation_year, tmax, tmin)
SELECT
    time_bucket('1 day', a.observation_timestamp)::DATE AS observation_date,  -- Daily bucket
    a.station_id,                                                -- Station ID
    a.year AS observation_year,
    MAX(a.value) AS tmax,                                        -- Maximum observed temperature per day
    MIN(a.value) AS tmin                                         -- Minimum observed temperature per day
FROM $MAIN_TABLE a
WHERE a.observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')     -- Only consider relevant observation types
  AND a.observation_timestamp <= '$CUTOFF_DATE'
GROUP BY observation_date, a.station_id, observation_year;
EOF
)

CREATE_INDICES=$( cat <<EOF
-- Composite index to support filtering on tmin and tmax, and grouping by station_id
CREATE INDEX idx_${TEMPERATURE_TABLE}_composite
ON $TEMPERATURE_TABLE (tmin, tmax, station_id, observation_date, observation_year);

CREATE INDEX idx_${TEMPERATURE_TABLE}_tmin_gt0_tmax_lt350_partial
ON $TEMPERATURE_TABLE (tmin, tmax)
WHERE tmin > 0 AND tmax < 350;

CREATE INDEX idx_${TEMPERATURE_TABLE}_tmin_gt100_tmax_lt300_partial
ON $TEMPERATURE_TABLE (tmin, tmax)
WHERE tmin > 100 AND tmax < 300;

-- CREATE INDEX idx_${TEMPERATURE_TABLE}_brin_composite
--     ON $TEMPERATURE_TABLE USING brin (tmin, tmax, station_id, observation_date, observation_year);
EOF
)

echo "Recreating temperature observations table..."
time_cmd execute_sql "$RECREATE_TEMPERATURE_TABLE_SQL"
echo -e "Table '$TEMPERATURE_TABLE' is ready.\n"

echo "Upserting data into the temperature observations table..."
time_cmd execute_sql "$UPSERT_SQL"
echo -e "Data upserted successfully.\n"

echo "Creating indices on the table..."
time_cmd execute_sql "$CREATE_INDICES"
echo -e "Indices created successfully.\n"

echo "Analyzing the new table..."
time_cmd execute_sql "VACUUM ANALYZE $TEMPERATURE_TABLE;"
echo -e "Table has been analyzed and vacuumed.\n"
