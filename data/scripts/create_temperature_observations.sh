#!/bin/bash

# Source the shared functions and variables
source "$(dirname "$0")/common.sh"

# Define variables
PIVOT_TABLE="temperature_observations"

# SQL commands for creating the partitioned table
RECREATE_PIVOT_TABLE_SQL=$(cat <<EOF
DROP TABLE IF EXISTS $PIVOT_TABLE CASCADE;
CREATE TABLE IF NOT EXISTS $PIVOT_TABLE (
    station_id TEXT NOT NULL,
    date DATE NOT NULL,
    year INTEGER NOT NULL,
    tmax INTEGER,
    tmin INTEGER,
    state TEXT,
    county TEXT,
    PRIMARY KEY (station_id, date)
) PARTITION BY RANGE (date);
EOF
)

# SQL commands to create partitions for each year
CREATE_PARTITIONS_SQL=""
for year in {2014..2024}; do
    start_date="'$year-01-01'"
    end_year=$((year+1))
    end_date="'$end_year-01-01'"
    partition_table="${PIVOT_TABLE}_p${year}"
    # Append the SQL command with an actual newline
    CREATE_PARTITIONS_SQL+="CREATE TABLE IF NOT EXISTS $partition_table PARTITION OF $PIVOT_TABLE FOR VALUES FROM ($start_date) TO ($end_date);"$'\n'
done

# SQL command to insert/update data in the pivot table
UPSERT_PIVOT_SQL=$(cat <<EOF
INSERT INTO $PIVOT_TABLE
(station_id, date, year, tmax, tmin, state, county)
SELECT
    wo.station_id,
    wo.observation_date AS date,
    EXTRACT(YEAR FROM wo.observation_date)::INTEGER AS year,
    COALESCE(
        MAX(CASE WHEN wo.observation_type = 'TMAX' THEN wo.value END),
        MAX(CASE WHEN wo.observation_type = 'TOBS' THEN wo.value END),
        MAX(CASE WHEN wo.observation_type = 'TAVG' THEN wo.value END)
    ) AS tmax,
    COALESCE(
        MIN(CASE WHEN wo.observation_type = 'TMIN' THEN wo.value END),
        MIN(CASE WHEN wo.observation_type = 'TOBS' THEN wo.value END),
        MIN(CASE WHEN wo.observation_type = 'TAVG' THEN wo.value END)
    ) AS tmin,
    ws.state,
    uc.namelsad AS county
FROM
    weather_observations wo
JOIN
    weather_stations ws ON wo.station_id = ws.station_id
JOIN
    us_counties uc ON ST_Within(ws.geom, uc.geom)
WHERE
    wo.observation_type IN ('TMAX', 'TMIN', 'TOBS', 'TAVG')
GROUP BY
    wo.station_id,
    wo.observation_date,
    ws.state,
    uc.namelsad
ON CONFLICT (station_id, date)
DO UPDATE SET
    year = EXCLUDED.year,
    tmax = EXCLUDED.tmax,
    tmin = EXCLUDED.tmin,
    state = EXCLUDED.state,
    county = EXCLUDED.county
;
EOF
)

VORONOI_AREAS_TABLE=temperature_weather_stations_areas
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
    FROM countries a
    WHERE a.name = 'United States of America'
),
-- Step 2: Filter and Prepare Weather Stations
temperature_weather_stations AS (
    SELECT DISTINCT station_id
    FROM $PIVOT_TABLE
),
weather_stations_3857 AS (
    SELECT b.station_id,
        ST_Transform(b.geom, 3857) AS geom_3857
    FROM temperature_weather_stations a
        LEFT JOIN weather_stations b ON a.station_id = b.station_id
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

# SQL commands to create indexes for optimization
CREATE_INDICES=$(cat <<EOF
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_temp_date ON $PIVOT_TABLE (tmin, tmax, date);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_station_state_county_geom ON $PIVOT_TABLE (station_id, state, county, year);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_temp_year ON $PIVOT_TABLE (tmin, tmax, year);
CREATE INDEX idx_${PIVOT_TABLE}_tmin_tmax_station_id ON $PIVOT_TABLE (tmin, tmax, station_id);
CREATE INDEX brin_idx_${PIVOT_TABLE}_tmin_tmax ON $PIVOT_TABLE USING brin (tmin, tmax);
EOF
)

# Execute all SQL commands
echo "Creating pivot table ..."
time_cmd execute_sql "$RECREATE_PIVOT_TABLE_SQL"
echo -e "Pivot table '$PIVOT_TABLE' is ready.\n"

echo "Creating partitions for each year..."
time_cmd execute_sql "$CREATE_PARTITIONS_SQL"
echo -e "Partitions created successfully.\n"

echo "Inserting or updating data into the pivot table..."
time_cmd execute_sql "$UPSERT_PIVOT_SQL"
echo -e "Data upsert completed.\n"

echo "Creating indexes on the pivot table..."
time_cmd execute_sql "$CREATE_INDICES"
echo -e "Indexes created successfully.\n"

echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $PIVOT_TABLE;"
echo -e "Table has been amalyzed and vacuumed.\n"

echo "Recreating voronoi area table ..."
time_cmd execute_sql "$RECREATE_VORONOI_AREAS"
echo -e "voronoi area table '$VORONOI_AREAS_TABLE' is ready.\n"

echo "Inserting or updating data into the Voronoi area table..."
time_cmd execute_sql "$UPSERT_VORONOI_AREAS_SQL"
echo -e "Data upsert completed.\n"

echo "Analyzing the new table ..."
time_cmd execute_sql "VACUUM ANALYZE $VORONOI_AREAS_TABLE;"
echo "Table has been amalyzed and vacuumed"
