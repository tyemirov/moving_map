EXPLAIN ANALYZE
WITH daily_matches AS (
    SELECT
        a.station_id,
        a.year,
        a.day_bucket
    FROM
        temperature_observations a
    WHERE
        a.tmin > 60 and tmax < 320
)
SELECT
    dm.station_id,
    FLOOR((COUNT(dm.day_bucket)::FLOAT) / COUNT(DISTINCT dm.year)) AS avg_matching_days_per_year
FROM
    daily_matches dm
GROUP BY
    dm.station_id
ORDER BY
    avg_matching_days_per_year DESC;
