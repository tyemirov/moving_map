import { requestNominatim } from "./nominatim.js";

const geocoderConfig = {
  forwardGeocode: async ({ query }) => {
    const features = [];
    try {
      const geojson = await requestNominatim("search", {
        q: query,
        format: "geojson",
        polygon_geojson: "1",
        addressdetails: "1",
        limit: "5",
      });

      for (const feature of geojson.features ?? []) {
        const bounds = Array.isArray(feature?.bbox) ? feature.bbox : [];
        const [west, south, east, north] = bounds;
        const point = feature?.geometry?.type === "Point" ? feature.geometry.coordinates : null;
        const center = [west, south, east, north].every(Number.isFinite)
          ? [(west + east) / 2, (south + north) / 2]
          : Array.isArray(point) && point.slice(0, 2);
        const name = feature?.properties?.display_name;
        if (!center || center.length !== 2 || !center.every(Number.isFinite) || !name) {
          continue;
        }

        features.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: center },
          place_name: name,
          properties: feature.properties,
          text: name,
          place_type: ["place"],
          center,
        });
      }
    } catch (error) {
      console.error("Place search failed:", error);
    }

    return { features };
  },
};

export const geocoderControl = new MaplibreGeocoder(geocoderConfig, {
  maplibregl,
  minLength: 3,
  limit: 5,
  debounceSearch: 300,
  flyTo: true,
  placeholder: "Search for a place",
  zoom: 12,
  enableEventLogging: false,
});
