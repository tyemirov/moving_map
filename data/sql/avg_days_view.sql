EXPLAIN ANALYZE
WITH daily_matches AS (
    SELECT a.station_id,
        a.year,
        a.day_bucket
    FROM temperature_observations a
    WHERE a.tmin > -100
        and a.tmax < 260
),
days_per_condition as (
    SELECT dm.station_id,
        FLOOR(
            (COUNT(dm.day_bucket)::FLOAT) / COUNT(DISTINCT dm.year)
        ) AS avg_matching_days_per_year
    FROM daily_matches dm
    GROUP BY dm.station_id
)
SELECT b.station_id,
    b.avg_matching_days_per_year,
    a.geom
FROM days_per_condition b
    left join temperature_weather_stations_areas a On b.station_id = a.station_id
ORDER BY avg_matching_days_per_year DESC;