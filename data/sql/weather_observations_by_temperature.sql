-- EXPLAIN ANALYZE
WITH weather_observations_with_year AS (
    -- Calculate the number of matching days per station per year
    SELECT a.*,
           EXTRACT(YEAR FROM a.observation_date) AS year
    FROM weather_observations a
),
yearly_matching_days AS (
    -- Calculate the number of matching days per station per year
    SELECT b.state,
           a.station_id,
           b.geom,
           a.year,
           COUNT(DISTINCT a.observation_date) AS matching_days
    FROM weather_observations_with_year a
    JOIN weather_stations b ON a.station_id = b.station_id
    WHERE a.observation_type IN ('TMIN', 'TMAX', 'TOBS', 'TAVG')
      AND a.value BETWEEN 50 AND 300
    GROUP BY b.state,
             a.station_id,
             b.geom,
             a.year
),
station_years AS (
    -- Calculate the number of distinct years each station has data for
    SELECT station_id,
           COUNT(DISTINCT year) AS num_years
    FROM yearly_matching_days
    GROUP BY station_id
),
avg_matching_days_per_station AS (
    -- Calculate the average number of matching days per station across all years
    SELECT ymd.station_id,
           ymd.state,
           ymd.geom,
           COALESCE(
               SUM(ymd.matching_days) / NULLIF(sy.num_years, 0),
               0
           ) AS avg_matching_days_per_year
    FROM yearly_matching_days ymd
    JOIN station_years sy ON ymd.station_id = sy.station_id
    GROUP BY ymd.station_id,
             ymd.state,
             ymd.geom,
             sy.num_years
)
SELECT station_id,
       state,
       geom,
       FLOOR(avg_matching_days_per_year) AS avg_matching_days_per_year
FROM avg_matching_days_per_station
ORDER BY avg_matching_days_per_year DESC;
