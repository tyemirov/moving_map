EXPLAIN ANALYZE
WITH filtered_observations AS (
    SELECT
        a.station_id,
        a.year,
        a.observation_timestamp::date AS observation_date
    FROM weather_observations a
    WHERE a.observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')
      AND a.value BETWEEN 50 AND 300
      AND a.observation_timestamp BETWEEN '2019-01-01' AND '2024-01-01'
)
SELECT
    station_id,
    FLOOR(AVG(matching_days_per_year)) AS avg_matching_days_per_year
FROM (
    SELECT
        station_id,
        year,
        COUNT(DISTINCT observation_date) AS matching_days_per_year
    FROM filtered_observations
    GROUP BY station_id, year
) yearly_data
GROUP BY station_id
ORDER BY avg_matching_days_per_year DESC;
