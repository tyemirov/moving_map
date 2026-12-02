CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE us_counties (
    id integer PRIMARY KEY, namelsad text, aland bigint, awater bigint,
    geom geometry(MultiPolygon, 4326)
);
INSERT INTO us_counties VALUES
    (1, 'Fixture County', 1000, 0, ST_Multi(ST_MakeEnvelope(-98.60, 39.43, -98.40, 39.57, 4326)));
CREATE INDEX ON us_counties USING gist (geom);

CREATE TABLE us_counties_centroid (
    id integer PRIMARY KEY, county_name text, geom geometry(Point, 4326)
);
INSERT INTO us_counties_centroid
SELECT id, namelsad, ST_Centroid(geom) FROM us_counties;

CREATE TABLE us_zipcodes (zcta5ce20 text PRIMARY KEY, geom geometry(MultiPolygon, 4326));
INSERT INTO us_zipcodes SELECT '00001', geom FROM us_counties;

CREATE TABLE temperature_weather_stations_areas (
    station_id text PRIMARY KEY, geom geometry(MultiPolygon, 4326)
);
INSERT INTO temperature_weather_stations_areas SELECT 'US000000001', geom FROM us_counties;

CREATE TABLE temperature_observations_by_year (
    station_id text, tmin integer, tmax integer, observation_year integer
);
INSERT INTO temperature_observations_by_year VALUES
    ('US000000001', 2, 15, 2023),
    ('US000000001', 10, 16, 2023),
    ('US000000001', 20, 25, 2023),
    ('US000000001', 1, 27, 2024),
    ('US000000001', 10, 320, 2024);
