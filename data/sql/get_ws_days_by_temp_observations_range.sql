-- Cover the station and year lookup used by the weather tile query.
CREATE INDEX IF NOT EXISTS temperature_observations_by_year_tile_idx
    ON public.temperature_observations_by_year (station_id, observation_year)
    INCLUDE (tmin, tmax);

CREATE OR REPLACE FUNCTION public.get_ws_days_by_temp_range(
    z INTEGER DEFAULT 5,
    x INTEGER DEFAULT 5,
    y INTEGER DEFAULT 12,
    min_temp NUMERIC DEFAULT -100,
    max_temp NUMERIC DEFAULT 300
)
RETURNS BYTEA
LANGUAGE plpgsql
STABLE
PARALLEL SAFE
SET jit = off
AS $$
DECLARE
    tile_bounds geometry;
    station_bounds geometry;
BEGIN
    IF z < 0 OR z > 30 THEN
        RAISE EXCEPTION 'invalid tile zoom %', z;
    END IF;
    IF x < 0 OR y < 0 OR x >= (1::bigint << z) OR y >= (1::bigint << z) THEN
        RAISE EXCEPTION 'invalid tile coordinate (%, %, %)', z, x, y;
    END IF;

    tile_bounds := ST_TileEnvelope(z, x, y);
    station_bounds := ST_Transform(tile_bounds, 4326);

    RETURN (
        WITH tiles AS (
            SELECT
                ST_AsMVTGeom(ST_Transform(station.geom, 3857), tile_bounds) AS geom,
                matches.avg_matching_days_per_year
            FROM public.temperature_weather_stations_areas AS station
            CROSS JOIN LATERAL (
                SELECT floor(count(*)::numeric / nullif(count(DISTINCT observation_year), 0))::integer
                    AS avg_matching_days_per_year
                FROM public.temperature_observations_by_year AS observation
                WHERE observation.station_id = station.station_id
                  AND observation.tmin > min_temp
                  AND observation.tmax < max_temp
            ) AS matches
            WHERE ST_Intersects(station.geom, station_bounds)
              AND matches.avg_matching_days_per_year IS NOT NULL
        )
        SELECT coalesce(ST_AsMVT(tiles, 'get_ws_days_by_temp_range', 4096, 'geom'), ''::bytea)
        FROM tiles
        WHERE geom IS NOT NULL
    );
END;
$$;
