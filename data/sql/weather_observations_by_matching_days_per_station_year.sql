-- EXPLAIN ANALYZE
WITH daily_matches AS (SELECT a.station_id,
                              a.observation_year,
                              a.observation_date
                       FROM temperature_observations_by_year a
                       WHERE a.tmin > 55
                         and a.tmax < 320)
SELECT FLOOR((COUNT(dm.observation_date)::FLOAT) / COUNT(DISTINCT dm.observation_year)) AS avg_matching_days_per_year,
       b.geom
FROM daily_matches dm
         join temperature_weather_stations_areas b on dm.station_id = b.station_id
GROUP BY dm.station_id, b.geom
-- ORDER BY avg_matching_days_per_year DESC;
