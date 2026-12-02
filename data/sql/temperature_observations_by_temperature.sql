-- EXPLAIN ANALYZE
WITH yearly_matching_days AS (
    -- Calculate the number of matching days per station per year
    SELECT station_id,
        state,
        county,
        geom,
        year,
        -- Use the year from the denormalized table
        COUNT(date) AS matching_days
    FROM temperature_observations
    WHERE tmin BETWEEN 50 AND 300
        AND tmax BETWEEN 50 AND 300
    GROUP BY station_id,
        state,
        county,
        geom,
        year -- Group by year directly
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
        ymd.county,
        ymd.geom,
        COALESCE(
            SUM(ymd.matching_days) / NULLIF(sy.num_years, 0),
            0
        ) AS avg_matching_days_per_year
    FROM yearly_matching_days ymd
        JOIN station_years sy ON ymd.station_id = sy.station_id
    GROUP BY ymd.station_id,
        ymd.state,
        ymd.county,
        ymd.geom,
        sy.num_years
) -- Select the final data to return in the MVT format
SELECT station_id,
    state,
    county,
    geom,
    FLOOR(avg_matching_days_per_year) AS avg_matching_days_per_year
FROM avg_matching_days_per_station
order by 5 desc