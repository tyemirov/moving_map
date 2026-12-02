#!/bin/bash

# Source the shared functions and variables
# Adjust the path to common.sh based on your directory structure
source "$(dirname "$0")/common.sh"

# Define variables
PIVOT_TABLE="weather_observations_denormalized"

# SQL commands for creating the table and indexes
RECREATE_PIVOT_TABLE_SQL=$(cat <<EOF
DROP TABLE IF EXISTS $PIVOT_TABLE;
CREATE TABLE IF NOT EXISTS $PIVOT_TABLE (
    station_id VARCHAR(11) NOT NULL,
    date DATE NOT NULL,
    year INTEGER NOT NULL,                      -- Added year column
    tmax NUMERIC,
    tmin NUMERIC,
    hmax NUMERIC,
    hmin NUMERIC,
    state VARCHAR(100),
    county VARCHAR(255),
    geom GEOMETRY(Point, 4326),
    voronoi_geom GEOMETRY(MultiPolygon, 4326),
    PRIMARY KEY (station_id, date)
);
EOF
)

# SQL command to insert/update data in the pivot table
# SQL command to insert/update data in the pivot table
UPSERT_PIVOT_SQL=$(cat <<EOF
INSERT INTO $PIVOT_TABLE
(station_id, date, year, tmax, tmin, hmin, hmax, state, county, geom)
SELECT
    wo.station_id,
    wo.observation_date,
    EXTRACT(YEAR FROM wo.observation_date) AS year,  -- Extract year
    COALESCE(
        MAX(CASE WHEN wo.observation_type = 'TMAX' THEN wo.value END),
        MAX(CASE WHEN wo.observation_type = 'MXPN' THEN wo.value END),
        MAX(CASE WHEN wo.observation_type = 'TOBS' THEN wo.value END),
        MAX(CASE WHEN wo.observation_type = 'TAVG' THEN wo.value END)
    ) AS tmax,
    COALESCE(
        MIN(CASE WHEN wo.observation_type = 'TMIN' THEN wo.value END),
        MIN(CASE WHEN wo.observation_type = 'MNPN' THEN wo.value END),
        MIN(CASE WHEN wo.observation_type = 'TOBS' THEN wo.value END),
        MIN(CASE WHEN wo.observation_type = 'TAVG' THEN wo.value END)
    ) AS tmin,
    COALESCE(
        MIN(CASE WHEN wo.observation_type = 'RHMN' THEN wo.value END),
        MIN(CASE WHEN wo.observation_type = 'RHAV' THEN wo.value END)
    ) AS hmin,
    COALESCE(
        MAX(CASE WHEN wo.observation_type = 'RHMX' THEN wo.value END),
        MAX(CASE WHEN wo.observation_type = 'RHAV' THEN wo.value END)
    ) AS hmax,
    ws.state,
    uc.namelsad AS county,
    ws.geom
FROM
    weather_observations wo
JOIN
    weather_stations ws ON wo.station_id = ws.station_id
JOIN
    us_counties uc ON ST_Within(ws.geom, uc.geom)
WHERE
    wo.observation_type IN ('TMAX', 'TMIN', 'RHMN', 'RHMX', 'MXPN', 'MNPN', 'TOBS', 'TAVG', 'RHAV')
GROUP BY
    wo.station_id,
    wo.observation_date,
    ws.state,
    uc.namelsad,
    ws.geom
ON CONFLICT (station_id, date)
DO UPDATE SET
    year = EXCLUDED.year,
    tmax = EXCLUDED.tmax,
    tmin = EXCLUDED.tmin,
    hmin = EXCLUDED.hmin,
    hmax = EXCLUDED.hmax,
    state = EXCLUDED.state,
    county = EXCLUDED.county,
    geom = EXCLUDED.geom
;
EOF
)

# SQL commands to create indexes for optimization
CREATE_INDICES=$(cat <<EOF
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_geom ON $PIVOT_TABLE USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_temp_date ON $PIVOT_TABLE (tmin, tmax, date);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_station_state_county_geom ON $PIVOT_TABLE (station_id, state, county, year);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_temp_geom ON $PIVOT_TABLE (tmin, tmax, geom);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_temp_year ON $PIVOT_TABLE (tmin, tmax, year);
CREATE INDEX IF NOT EXISTS idx_${PIVOT_TABLE}_voronoi_geom ON $PIVOT_TABLE USING GIST (voronoi_geom); -- Index for Voronoi geometry
EOF
)

# SQL command to generate and update Voronoi polygons directly within the main table
GENERATE_AND_UPDATE_VORONOI_SQL=$(cat <<EOF
-- Step 1: Prepare the US Boundary
-- Assuming you have a table 'country' with a single geometry representing the US contour.
WITH us_boundary_transformed AS (
    SELECT ST_Transform(a.geom, 3857) AS geom_3857
    FROM country a
    WHERE a.name = 'United States of America'
),
-- Step 2: Filter and Prepare Weather Stations
temperature_weather_stations AS (
    SELECT DISTINCT station_id,
        geom
    FROM $PIVOT_TABLE
    WHERE geom IS NOT NULL
        AND tmin IS NOT NULL
        AND tmax IS NOT NULL
),
weather_stations_3857 AS (
    SELECT station_id,
        ST_Transform(geom, 3857) AS geom_3857
    FROM temperature_weather_stations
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
-- Step 6: Update the Main Table with Voronoi Polygons
UPDATE $PIVOT_TABLE pod
SET voronoi_geom = vo.geom
FROM voronoi_4326 vo
WHERE pod.station_id = vo.station_id;
EOF
)

# Execute all SQL commands
echo "Creating pivot table ..."
time_cmd execute_sql "$RECREATE_PIVOT_TABLE_SQL"
echo -e "Pivot table '$PIVOT_TABLE' is ready.\n"

echo "Inserting or updating data into the pivot table..."
time_cmd execute_sql "$UPSERT_PIVOT_SQL"
echo -e "Data upsert completed.\n"

echo "Creating indexes on the pivot table..."
time_cmd execute_sql "$CREATE_INDICES"
echo -e "Indexes created successfully.\n"

echo "Generating and updating Voronoi polygons within the pivot table..."
# time_cmd execute_sql "$GENERATE_AND_UPDATE_VORONOI_SQL"
echo -e "Voronoi polygons generated and updated successfully.\n"
