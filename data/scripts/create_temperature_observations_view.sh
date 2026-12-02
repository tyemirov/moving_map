#!/bin/bash

# Source the shared functions and variables
source "$(dirname "$0")/common.sh"

# override .env file location
ENV_FILE="../../.timescale.env"
check_file_exists "$ENV_FILE"

# Define variables
MAIN_TABLE="weather_observations"
TEMPERATURE_MATERIALIZED_VIEW="temperature_observations"
VORONOI_AREAS_TABLE="temperature_weather_stations_areas"
WEATHER_STATIONS_TABLE="weather_stations"
COUNTRIES_TABLE="countries"

DROP_MATEERIALIZED_TEMPERATURE_VIEW_SQL="DROP MATERIALIZED VIEW IF EXISTS $TEMPERATURE_MATERIALIZED_VIEW CASCADE;"

CREATE_MATERIALIZED_TEMPERATURE_VIEW_SQL=$(
    cat <<EOF
CREATE MATERIALIZED VIEW $TEMPERATURE_MATERIALIZED_VIEW AS
SELECT
    time_bucket('1 day', a.observation_timestamp) AS day_bucket,  -- Daily bucket
    a.station_id,                                                -- Station ID
    a.year,
    MAX(a.value) AS tmax,                                        -- Maximum observed temperature per day
    MIN(a.value) AS tmin                                         -- Minimum observed temperature per day
FROM $MAIN_TABLE a
WHERE a.observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')     -- Only consider relevant observation types
  AND a.observation_timestamp <= '2023-12-31'
GROUP BY day_bucket, a.station_id, a.year;
EOF
)

CREATE_INDICES=$( cat <<EOF
-- Composite index to support filtering on tmin and tmax, and grouping by station_id
CREATE INDEX idx_${TEMPERATURE_MATERIALIZED_VIEW}_tmin_tmax_station_day_year
ON $TEMPERATURE_MATERIALIZED_VIEW (tmin, tmax, station_id, day_bucket, year);

CREATE INDEX idx_${TEMPERATURE_MATERIALIZED_VIEW}_brin_composite
    ON $TEMPERATURE_MATERIALIZED_VIEW USING brin (tmin, tmax, station_id, day_bucket, year);

-- Index to support joining with temperature_weather_stations_areas
CREATE INDEX idx_${TEMPERATURE_MATERIALIZED_VIEW}_station_id
ON $TEMPERATURE_MATERIALIZED_VIEW (station_id);

-- Index on day_bucket if range queries on dates are frequent
CREATE INDEX idx_${TEMPERATURE_MATERIALIZED_VIEW}_day_bucket
ON $TEMPERATURE_MATERIALIZED_VIEW (day_bucket);
EOF
)

RECREATE_VORONOI_AREAS=$(cat <<EOF
DROP TABLE IF EXISTS $VORONOI_AREAS_TABLE;
CREATE TABLE temperature_weather_stations_areas (
    station_id TEXT PRIMARY KEY,
    -- Adjust the data type as necessary
    geom GEOMETRY(MultiPolygon, 4326) -- Adjust the geometry type and SRID if different
)
;
EOF
)

UPSERT_VORONOI_AREAS_SQL=$(cat <<EOF
WITH us_boundary_transformed AS (
    SELECT ST_Transform(a.geom, 3857) AS geom_3857
    FROM $COUNTRIES_TABLE a
    WHERE a.name = 'United States of America'
),
-- Step 2: Filter and Prepare Weather Stations
temperature_weather_stations AS (
    SELECT DISTINCT station_id
    FROM $TEMPERATURE_MATERIALIZED_VIEW
),
weather_stations_3857 AS (
    SELECT b.station_id,
        ST_Transform(b.geom, 3857) AS geom_3857
    FROM temperature_weather_stations a
        LEFT JOIN $WEATHER_STATIONS_TABLE b ON a.station_id = b.station_id
),
-- Step 3: Generate a Single Voronoi Diagram for All Weather Stations
voronoi_all AS (
    SELECT (
            ST_Dump(
                ST_VoronoiPolygons(ST_Collect(ws.geom_3857), 0.0001)
            )
        ).geom AS voronoi_geom
    FROM weather_stations_3857 ws
),
-- Step 4: Associate Each Voronoi Polygon with Its Corresponding Weather Station
voronoi_with_station AS (
    SELECT ws.station_id,
        ST_Intersection(va.voronoi_geom, ub.geom_3857) AS voronoi_clipped_geom
    FROM voronoi_all va
        JOIN weather_stations_3857 ws ON ST_Contains(va.voronoi_geom, ws.geom_3857)
        CROSS JOIN us_boundary_transformed ub
    WHERE ST_Intersects(va.voronoi_geom, ub.geom_3857)
),
-- Step 5: Transform Clipped Voronoi Polygons Back to SRID 4326
voronoi_4326 AS (
    SELECT station_id,
        ST_SetSRID(ST_Transform(voronoi_clipped_geom, 4326), 4326) AS geom
    FROM voronoi_with_station
    WHERE NOT ST_IsEmpty(voronoi_clipped_geom)
)
INSERT INTO $VORONOI_AREAS_TABLE (station_id, geom)
SELECT station_id,
    geom
FROM voronoi_4326;
EOF
)

echo "Drop materialized view ..."
# time_cmd execute_sql "$DROP_MATEERIALIZED_TEMPERATURE_VIEW_SQL"
echo -e "Materialized view '$TEMPERATURE_MATERIALIZED_VIEW' dropped.\n"

# Execute all SQL commands
echo "Creating materialized view ..."
# time_cmd execute_sql "$CREATE_MATERIALIZED_TEMPERATURE_VIEW_SQL"
echo -e "Materialized view '$TEMPERATURE_MATERIALIZED_VIEW' is ready.\n"

echo "Creating indices on the materialized view..."
# time_cmd execute_sql "$CREATE_INDICES"
echo -e "Indices created successfully.\n"

echo "Analyzing the new view ..."
# time_cmd execute_sql "VACUUM ANALYZE $TEMPERATURE_MATERIALIZED_VIEW;"
echo -e "Materialized view has been amalyzed and vacuumed.\n"

echo "Recreating voronoi area table ..."
# time_cmd execute_sql "$RECREATE_VORONOI_AREAS"
echo -e "voronoi area table '$VORONOI_AREAS_TABLE' is ready.\n"

echo "Inserting or updating data into the Voronoi area table..."
time_cmd execute_sql "$UPSERT_VORONOI_AREAS_SQL"
echo -e "Data upsert completed.\n"

echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $VORONOI_AREAS_TABLE;"
echo "Table has been amalyzed and vacuumed"
