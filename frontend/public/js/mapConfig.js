// @ts-check

const serviceOrigin = new URL(
  /** @type {HTMLMetaElement} */ (document.querySelector('meta[name="service-origin"]')).content,
  window.location.origin,
);
const vectorServer = new URL("/pg_tileserv/", serviceOrigin).href;
const fontServer = new URL("/tileserver/", serviceOrigin).href;
const nominatimServer = new URL("/nominatim/", serviceOrigin).href;

// Source names
const sourceNames = {
  usCounties: "public.us_counties", // Actual source-layer name for counties
  usCountiesCentroids: "public.us_counties_centroid", // Actual source-layer name for centroids
  weatherStationDays: "public.weather_station_days",
};

// Source layers
const sourceLayers = {
  usCounties: "public.us_counties",
  usCountiesCentroids: "public.us_counties_centroid",
  weatherStationDays: "public.weather_station_days",
};

// Function to build tile URLs dynamically
/**
 * @param {string} sourceName
 * @param {string} props
 */
const buildTileUrl = (sourceName, props) =>
  `${vectorServer}${sourceName}/{z}/{x}/{y}.pbf${props}`;

// URL configurations
const vectorUrls = {
  usCounties: buildTileUrl(
    sourceNames.usCounties,
    "?properties=namelsad,aland,awater"
  ),
  usCountiesCentroids: buildTileUrl(
    sourceNames.usCountiesCentroids,
    "?properties=county_name"
  ),
  weatherStationDays: buildTileUrl(
    sourceNames.weatherStationDays,
    "?properties=avg_matching_days_per_year"
  ),
};

// Configuration for map and sources
export const config = {
  fontServer: `${fontServer}fonts/{fontstack}/{range}.pbf`,
  vectorSources: {
    usCounties: vectorUrls.usCounties,
    usCountiesCentroids: vectorUrls.usCountiesCentroids,
    weatherStationDays: vectorUrls.weatherStationDays,
  },
  nominatimServer: {
    url: nominatimServer,
  },
  sourceNames, // Add source names to the config for later use
  sourceLayers, // Add source layers to the config for later use
  usCenter: /** @type {[number, number]} */ ([-98.5, 39.5]),
  usBounds: /** @type {[[number, number], [number, number]]} */ ([
    [-125.0, 24.396308], // Southwest
    [-66.93457, 49.384358], // Northeast
  ]),
};

/**
 * Map initialization configuration.
 * @satisfies {import("maplibre-gl").MapOptions}
 */
export const mapConfig = {
  container: "map",
  style: {
    version: 8,
    glyphs: config.fontServer,
    sources: {
      [config.sourceNames.usCounties]: {
        type: "vector",
        tiles: [config.vectorSources.usCounties],
        minzoom: 4,
        maxzoom: 22,
      },
      [config.sourceNames.usCountiesCentroids]: {
        type: "vector",
        tiles: [config.vectorSources.usCountiesCentroids],
        minzoom: 4,
        maxzoom: 22,
      },
      [config.sourceNames.weatherStationDays]: {
        type: "vector",
        tiles: [config.vectorSources.weatherStationDays],
        minzoom: 8,
        maxzoom: 22,
      },
      "carto-light": {
        type: "raster",
        tiles: [
          "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png",
          "https://b.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png",
          "https://c.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png",
          "https://d.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png",
        ],
      },
    },
    layers: [
      // Basemap Raster Layer
      {
        id: "carto-light-layer",
        source: "carto-light",
        type: "raster",
        minzoom: 4,
        maxzoom: 22,
      },
      {
        id: "us-counties-layer",
        type: "fill",
        source: config.sourceNames.usCounties, // Use the dynamic source name
        "source-layer": config.sourceLayers.usCounties, // Use the source layer from config
        paint: { "fill-color": "#0000ff", "fill-opacity": 0.2 },
      },
      {
        id: "us-counties-label",
        type: "symbol",
        source: config.sourceNames.usCountiesCentroids, // Use the dynamic source name
        "source-layer": config.sourceLayers.usCountiesCentroids, // Use the source layer from config
        minzoom: 8,
        layout: {
          "text-field": ["get", "county_name"],
          "text-font": ["NotoSans-Regular"],
          "text-size": 12,
          "symbol-placement": "point",
          "text-anchor": "center",
        },
        paint: {
          "text-color": "#000000",
          "text-halo-color": "#ffffff",
          "text-halo-width": 1,
        },
      },
      // Choropleth Temperature Layer
      {
        id: "us-voronoi-temperature",
        type: "fill",
        source: config.sourceNames.weatherStationDays,
        "source-layer": config.sourceLayers.weatherStationDays,
        minzoom: 8,
        maxzoom: 22,
        paint: {
          "fill-color": [
            "interpolate",
            ["linear"],
            ["to-number", ["get", "avg_matching_days_per_year"]],
            0,
            "white",
            178,
            "#CFFDBC",
            365,
            "#66FF00",
          ],
          "fill-opacity": 0.5,
        },
      },
    ],
  },
  center: config.usCenter,
  zoom: 5,
  antialias: true,
  attributionControl: false,
};
