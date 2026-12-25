// @ts-check
import { MaplibreGeocoder, maplibregl } from "./libraries.js";
import { searchPlaces } from "./nominatim.js";

/** @typedef {import("@maplibre/maplibre-gl-geocoder").MaplibreGeocoderApi} MaplibreGeocoderApi */

/** @type {Pick<MaplibreGeocoderApi, "forwardGeocode">} */
const geocoderApi = {
  // The control shows a failed search as an error and an empty list as no results.
  forwardGeocode: async ({ query }) => {
    const places = await searchPlaces(String(query));
    return {
      type: "FeatureCollection",
      features: places.map(({ name, center, properties }) => ({
        id: name,
        type: "Feature",
        geometry: { type: "Point", coordinates: center },
        place_name: name,
        properties,
        text: name,
        place_type: ["place"],
        center,
      })),
    };
  },
};

// The control calls the missing reverseGeocode only when an option turns it on.
const completeApi = /** @type {MaplibreGeocoderApi} */ (/** @type {unknown} */ (geocoderApi));

export const geocoderControl = new MaplibreGeocoder(completeApi, {
  maplibregl,
  minLength: 3,
  limit: 5,
  debounceSearch: 300,
  flyTo: true,
  placeholder: "Search for a place",
  zoom: 12,
  enableEventLogging: false,
});

/** @type {WeakSet<object>} */
const reportedErrors = new WeakSet();

geocoderControl.on("error", ({ error }) => {
  console.error("Place search failed:", error);
  reportedErrors.add(error);
});

// The control also leaves each failed search as an unhandled rejection.
window.addEventListener("unhandledrejection", (event) => {
  if (reportedErrors.has(event.reason)) event.preventDefault();
});
