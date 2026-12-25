// @ts-check
// The scripts in index.html define these libraries as global variables.

/**
 * @typedef {object} BrowserLibraries
 * @property {typeof import("maplibre-gl")} maplibregl
 * @property {typeof import("@maplibre/maplibre-gl-geocoder").default} MaplibreGeocoder
 * @property {typeof import("@turf/turf")} turf
 */

export const { maplibregl, MaplibreGeocoder, turf } =
  /** @type {BrowserLibraries} */ (/** @type {unknown} */ (globalThis));
