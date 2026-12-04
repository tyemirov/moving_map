SET search_path TO :"stage", public;

UPDATE weather_stations SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326);
CREATE INDEX weather_stations_geom_idx ON weather_stations USING gist (geom);
ANALYZE weather_stations;
-- Build the tile lookup before taking any locks on the served tables.
CREATE INDEX temperature_observations_by_year_tile_idx
    ON temperature_observations_by_year (station_id, observation_year) INCLUDE (tmin, tmax);
ANALYZE temperature_observations_by_year;

CREATE MATERIALIZED VIEW us_counties_centroid AS
SELECT gid, ST_Centroid(geom)::geometry(Point, 4326) AS geom, namelsad AS county_name
FROM us_counties;
CREATE INDEX us_counties_centroid_geom_idx ON us_counties_centroid USING gist (geom);

DO $$
DECLARE
    layer record;
BEGIN
    FOR layer IN SELECT * FROM (VALUES
        ('us_states', 'name'),
        ('us_zipcodes', 'zcta5ce20'),
        ('us_ca_elementary_school_districts', 'name'),
        ('us_ca_secondary_school_districts', 'name'),
        ('us_ca_unified_school_districts', 'name')
    ) AS layers(table_name, name_column) LOOP
        EXECUTE format(
            'CREATE MATERIALIZED VIEW %I AS SELECT gid, ST_Centroid(geom)::geometry(Point,4326) AS geom,
                %I AS name FROM %I',
            layer.table_name || '_centroid', layer.name_column, layer.table_name
        );
        EXECUTE format('CREATE INDEX ON %I USING gist (geom)', layer.table_name || '_centroid');
    END LOOP;
END $$;

CREATE TEMP TABLE weather_outline AS
SELECT ST_Subdivide(ST_Transform(ST_CollectionExtract(ST_MakeValid(geom), 3), 3857)) AS geom
FROM countries WHERE adm0_a3 = 'USA';
CREATE INDEX ON weather_outline USING gist (geom);
ANALYZE weather_outline;

-- Several NOAA station IDs can share a site. Choose the site with the most
-- observations, then break ties by station ID so the cells are repeatable.
CREATE TEMP TABLE weather_sites AS
WITH coverage AS (
    SELECT station_id, count(*) AS readings FROM temperature_observations_by_year GROUP BY station_id
), projected AS (
    SELECT station.station_id, coverage.readings, ST_Transform(station.geom, 3857) AS geom
    FROM weather_stations AS station JOIN coverage USING (station_id)
    WHERE abs(latitude) < 85
)
SELECT DISTINCT ON (ST_X(site.geom), ST_Y(site.geom)) site.station_id, site.geom
FROM projected AS site
WHERE EXISTS (SELECT FROM weather_outline AS outline WHERE ST_Intersects(outline.geom, site.geom))
ORDER BY ST_X(site.geom), ST_Y(site.geom), site.readings DESC, site.station_id;
CREATE INDEX ON weather_sites USING gist (geom);
ANALYZE weather_sites;

CREATE TABLE temperature_weather_stations_areas (
    station_id text PRIMARY KEY,
    geom geometry(MultiPolygon, 4326) NOT NULL
);
WITH cells AS MATERIALIZED (
    SELECT (ST_Dump(ST_VoronoiPolygons(
        ST_Collect(geom), 0, (SELECT ST_Extent(outline.geom)::geometry FROM weather_outline AS outline)
    ))).geom
    FROM weather_sites
), pieces AS (
    SELECT site.station_id, ST_Intersection(cell.geom, outline.geom) AS geom
    FROM cells AS cell
    JOIN weather_sites AS site ON ST_Covers(cell.geom, site.geom)
    JOIN weather_outline AS outline ON ST_Intersects(cell.geom, outline.geom)
), areas AS (
    SELECT station_id, ST_CollectionExtract(ST_UnaryUnion(ST_Collect(geom)), 3) AS geom
    FROM pieces GROUP BY station_id
)
INSERT INTO temperature_weather_stations_areas
SELECT station_id, ST_Multi(ST_Transform(geom, 4326))
FROM areas WHERE NOT ST_IsEmpty(geom);
CREATE INDEX temperature_weather_stations_areas_geom_idx
    ON temperature_weather_stations_areas USING gist (geom);
ANALYZE temperature_weather_stations_areas;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM us_counties_centroid)
        OR NOT EXISTS (SELECT FROM us_states)
        OR NOT EXISTS (SELECT FROM us_zipcodes)
        OR NOT EXISTS (SELECT FROM us_coastline)
        OR NOT EXISTS (SELECT FROM us_ca_elementary_school_districts)
        OR NOT EXISTS (SELECT FROM us_ca_secondary_school_districts)
        OR NOT EXISTS (SELECT FROM us_ca_unified_school_districts)
        OR NOT EXISTS (SELECT FROM temperature_weather_stations_areas) THEN
        RAISE EXCEPTION 'A required map layer is empty';
    END IF;
    IF EXISTS (
        SELECT FROM temperature_weather_stations_areas WHERE ST_IsEmpty(geom) OR NOT ST_IsValid(geom)
    ) THEN
        RAISE EXCEPTION 'Invalid weather layer geometry';
    END IF;
END $$;
