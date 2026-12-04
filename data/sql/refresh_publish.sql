SELECT pg_advisory_xact_lock(502806118);

CREATE TABLE IF NOT EXISTS public.map_refresh_status (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    refreshed_at timestamptz NOT NULL,
    tiger_year integer NOT NULL,
    temperature_rows bigint NOT NULL,
    observation_start date NOT NULL,
    observation_end date NOT NULL,
    counties bigint NOT NULL,
    weather_areas bigint NOT NULL,
    sources jsonb NOT NULL
);

SET LOCAL search_path TO :"stage", public;
CREATE TEMP TABLE refresh_counts ON COMMIT DROP AS
SELECT count(*) AS temperature_rows,
       min(observation_date) AS observation_start,
       max(observation_date) AS observation_end,
       (SELECT count(*) FROM us_counties) AS counties,
       (SELECT count(*) FROM temperature_weather_stations_areas) AS weather_areas
FROM temperature_observations_by_year;

DO $$
BEGIN
    IF (SELECT observation_end FROM refresh_counts) <
        (SELECT observation_end FROM public.map_refresh_status) THEN
        RAISE EXCEPTION 'The refresh would move weather data backwards';
    END IF;
END $$;

-- Fail and preserve the current layers if an external view depends on them.
DROP MATERIALIZED VIEW IF EXISTS public.us_counties_centroid;
DROP MATERIALIZED VIEW IF EXISTS public.us_states_centroid;
DROP MATERIALIZED VIEW IF EXISTS public.us_zipcodes_centroid;
DROP MATERIALIZED VIEW IF EXISTS public.us_ca_elementary_school_districts_centroid;
DROP MATERIALIZED VIEW IF EXISTS public.us_ca_secondary_school_districts_centroid;
DROP MATERIALIZED VIEW IF EXISTS public.us_ca_unified_school_districts_centroid;
DROP TABLE IF EXISTS public.temperature_weather_stations_areas;
DROP TABLE IF EXISTS public.temperature_observations_by_year;
DROP TABLE IF EXISTS public.weather_stations;
DROP TABLE IF EXISTS public.us_counties;
DROP TABLE IF EXISTS public.us_states;
DROP TABLE IF EXISTS public.us_zipcodes;
DROP TABLE IF EXISTS public.us_coastline;
DROP TABLE IF EXISTS public.us_ca_elementary_school_districts;
DROP TABLE IF EXISTS public.us_ca_secondary_school_districts;
DROP TABLE IF EXISTS public.us_ca_unified_school_districts;
DROP TABLE IF EXISTS public.countries;

ALTER TABLE :"stage".temperature_observations_by_year SET SCHEMA public;
ALTER TABLE :"stage".temperature_weather_stations_areas SET SCHEMA public;
ALTER TABLE :"stage".weather_stations SET SCHEMA public;
ALTER TABLE :"stage".us_counties SET SCHEMA public;
ALTER MATERIALIZED VIEW :"stage".us_counties_centroid SET SCHEMA public;
ALTER TABLE :"stage".us_states SET SCHEMA public;
ALTER TABLE :"stage".us_zipcodes SET SCHEMA public;
ALTER TABLE :"stage".us_coastline SET SCHEMA public;
ALTER TABLE :"stage".us_ca_elementary_school_districts SET SCHEMA public;
ALTER TABLE :"stage".us_ca_secondary_school_districts SET SCHEMA public;
ALTER TABLE :"stage".us_ca_unified_school_districts SET SCHEMA public;
ALTER TABLE :"stage".countries SET SCHEMA public;
ALTER MATERIALIZED VIEW :"stage".us_states_centroid SET SCHEMA public;
ALTER MATERIALIZED VIEW :"stage".us_zipcodes_centroid SET SCHEMA public;
ALTER MATERIALIZED VIEW :"stage".us_ca_elementary_school_districts_centroid SET SCHEMA public;
ALTER MATERIALIZED VIEW :"stage".us_ca_secondary_school_districts_centroid SET SCHEMA public;
ALTER MATERIALIZED VIEW :"stage".us_ca_unified_school_districts_centroid SET SCHEMA public;

INSERT INTO public.map_refresh_status
SELECT true, now(), :tiger_year, temperature_rows, observation_start, observation_end,
       counties, weather_areas, :'receipt'::jsonb
FROM refresh_counts
ON CONFLICT (singleton) DO UPDATE SET
    refreshed_at = EXCLUDED.refreshed_at, tiger_year = EXCLUDED.tiger_year,
    temperature_rows = EXCLUDED.temperature_rows, observation_start = EXCLUDED.observation_start,
    observation_end = EXCLUDED.observation_end, counties = EXCLUDED.counties,
    weather_areas = EXCLUDED.weather_areas, sources = EXCLUDED.sources;
