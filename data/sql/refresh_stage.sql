CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE :"stage".weather_stations (
    station_id text PRIMARY KEY,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    elevation double precision,
    state text,
    location_description text,
    distance double precision,
    direction text,
    geom geometry(Point, 4326)
);

CREATE UNLOGGED TABLE :"stage".daily_readings (
    station_id text NOT NULL, observation_date date NOT NULL, value integer NOT NULL
) WITH (autovacuum_enabled = false);

CREATE TABLE :"stage".temperature_observations_by_year (
    observation_date date NOT NULL,
    station_id text NOT NULL,
    observation_year integer NOT NULL,
    tmax integer NOT NULL,
    tmin integer NOT NULL,
    PRIMARY KEY (station_id, observation_date),
    CHECK (observation_year = EXTRACT(YEAR FROM observation_date) AND tmax >= tmin)
);
