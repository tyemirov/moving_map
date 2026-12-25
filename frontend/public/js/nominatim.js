// @ts-check
import { config } from "./mapConfig.js";

// Nominatim's answer to a reverse request without a result.
const NO_RESULT = "Unable to geocode";

/**
 * @typedef {object} Place
 * @property {string} name
 * @property {[number, number]} center Longitude and latitude.
 * @property {Record<string, unknown>} properties
 */

/**
 * @typedef {object} County
 * @property {string} county
 * @property {string} state
 */

/**
 * Return the features of a response, or fail when the response has another shape.
 * @param {string} endpoint
 * @param {Record<string, string>} parameters
 * @returns {Promise<any[]>}
 */
async function requestFeatures(endpoint, parameters) {
  const url = new URL(endpoint, config.nominatimServer.url);
  url.search = new URLSearchParams({ ...parameters, format: "geojson" }).toString();

  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Nominatim ${endpoint} returned HTTP ${response.status}`);
  }
  const body = await response.json().catch((/** @type {unknown} */ cause) => {
    throw new Error(`Nominatim ${endpoint} returned invalid JSON`, { cause });
  });
  if (body?.error === NO_RESULT) return [];
  if (!Array.isArray(body?.features)) {
    throw new Error(`Nominatim ${endpoint} returned a response without features`);
  }
  return body.features;
}

/**
 * @param {any} feature
 * @returns {[number, number] | null}
 */
function readCenter(feature) {
  const [west, south, east, north] = Array.isArray(feature?.bbox) ? feature.bbox : [];
  if ([west, south, east, north].every(Number.isFinite)) {
    return [(west + east) / 2, (south + north) / 2];
  }
  if (feature?.geometry?.type !== "Point") return null;
  const [longitude, latitude] = feature.geometry.coordinates ?? [];
  return [longitude, latitude].every(Number.isFinite) ? [longitude, latitude] : null;
}

/**
 * Find places by name. A result without a name or a position is left out.
 * @param {string} query
 * @returns {Promise<Place[]>}
 */
export async function searchPlaces(query) {
  const features = await requestFeatures("search", {
    q: query,
    polygon_geojson: "1",
    addressdetails: "1",
    limit: "5",
  });
  return features.flatMap((feature) => {
    const center = readCenter(feature);
    const name = feature?.properties?.display_name;
    return center && name ? [{ name, center, properties: feature.properties }] : [];
  });
}

/**
 * Find the county at a position.
 * @param {import("./mapEvents.js").Coordinates} position
 * @returns {Promise<County | null>}
 */
export async function findCounty({ latitude, longitude }) {
  const [feature] = await requestFeatures("reverse", {
    lat: String(latitude),
    lon: String(longitude),
    polygon_geojson: "0",
  });
  const { county, state } = feature?.properties?.address ?? {};
  return county && state ? { county, state } : null;
}

/**
 * Find the boundary of a county.
 * @param {County} county
 * @returns {Promise<import("geojson").Geometry | null>}
 */
export async function findCountyBoundary({ county, state }) {
  const [feature] = await requestFeatures("search", { county, state, polygon_geojson: "1", limit: "1" });
  return Array.isArray(feature?.geometry?.coordinates) ? feature.geometry : null;
}
