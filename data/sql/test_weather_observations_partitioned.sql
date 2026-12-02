SET enable_seqscan = OFF;

-- EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
WITH filtered_observations AS (
    SELECT
        a.station_id,
        b.state,
        b.geom,
        EXTRACT(YEAR FROM a.observation_date) AS year,
        a.observation_date
    FROM weather_observations a
    JOIN weather_stations b ON a.station_id = b.station_id
    WHERE a.observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')
      AND a.value BETWEEN 50 AND 300
      AND a.observation_date BETWEEN '2019-01-01' AND '2024-01-01'
)
SELECT
    station_id,
    state,
    geom,
    FLOOR(AVG(matching_days_per_year)) AS avg_matching_days_per_year
FROM (
    SELECT
        station_id,
        state,
        geom,
        year,
        COUNT(DISTINCT observation_date) AS matching_days_per_year
    FROM filtered_observations
    GROUP BY station_id, state, geom, year
) yearly_data
GROUP BY station_id, state, geom
ORDER BY avg_matching_days_per_year DESC;

-- Re-enable sequential scans after the query
SET enable_seqscan = ON;
