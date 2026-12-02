CREATE MATERIALIZED VIEW temperature_observations_view AS
SELECT station_id,
    observation_date,
    observation_year,
    COALESCE(
        MAX(
            CASE
                WHEN a.observation_type = 'TMAX' THEN a.value
            END
        ),
        MAX(
            CASE
                WHEN a.observation_type = 'TOBS' THEN a.value
            END
        ),
        MAX(
            CASE
                WHEN a.observation_type = 'TAVG' THEN a.value
            END
        )
    ) AS tmax,
    COALESCE(
        MIN(
            CASE
                WHEN a.observation_type = 'TMIN' THEN a.value
            END
        ),
        MIN(
            CASE
                WHEN a.observation_type = 'TOBS' THEN a.value
            END
        ),
        MIN(
            CASE
                WHEN a.observation_type = 'TAVG' THEN a.value
            END
        )
    ) AS tmin
    FROM weather_observations a
WHERE a.observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')
    and a.observation_date <= '2023-12-01'
GROUP BY a.station_id,
    a.observation_date,
    a.observation_year;

CREATE INDEX idx_temperature_observations_view_station_id_observation_year_observation_date
ON temperature_observations_view (station_id, observation_year, observation_date);
