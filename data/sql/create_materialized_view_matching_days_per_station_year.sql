DROP MATERIALIZED VIEW IF EXISTS temperature_observations CASCADE;
\g

CREATE MATERIALIZED VIEW temperature_observations WITH (timescaledb.continuous) AS
SELECT
    station_id,
    time_bucket('1 day', observation_date::TIMESTAMP) AS day_bucket,
    year,
    COALESCE(
        MAX(value) FILTER (WHERE observation_type = 'TMAX'),
        MAX(value) FILTER (WHERE observation_type = 'TOBS'),
        MAX(value) FILTER (WHERE observation_type = 'TAVG')
    ) AS tmax,
    COALESCE(
        MIN(value) FILTER (WHERE observation_type = 'TMIN'),
        MIN(value) FILTER (WHERE observation_type = 'TOBS'),
        MIN(value) FILTER (WHERE observation_type = 'TAVG')
    ) AS tmin
FROM weather_observations
WHERE observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')
  AND observation_date <= '2023-12-31'
GROUP BY station_id, day_bucket, year;
\g

CREATE INDEX idx_temp_obs_station_day_year
ON temperature_observations (station_id, day_bucket, year);
\g

CREATE INDEX idx_temp_obs_temperature
ON temperature_observations (tmin, tmax);
\g
-- CREATE INDEX idx_temperature_observations_view_station_id_observation_year_observation_date
-- ON temperature_observations_view (station_id, observation_year, observation_date);