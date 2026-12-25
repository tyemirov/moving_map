// @ts-check
import { mapConfig, config } from "./mapConfig.js";
import { homeControl } from "./homeControl.js";
import { geolocationControl } from "./geolocationControl.js";
import { geocoderControl } from "./geocoderControl.js";
import { maplibregl, turf } from "./libraries.js";
import { mapEvents } from "./mapEvents.js";
import { keepMapCurrent } from "./mapUpdates.js";
import { findCounty, findCountyBoundary } from "./nominatim.js";
import { clearNotice, showNotice } from "./notice.js";

const map = new maplibregl.Map(mapConfig);

function showUnitedStates() {
  map.fitBounds(config.usBounds, {
    padding: 10,
    maxZoom: 4, // Fit the entire US within this zoom level
    duration: 1000,
  });
}

/** @param {import("./mapEvents.js").LocatedEvent} event */
async function showCounty({ coords }) {
  clearNotice("location");
  try {
    const county = await findCounty(coords);
    const boundary = county && (await findCountyBoundary(county));
    if (!boundary) {
      showNotice("location", "No county was found at your location.");
      return;
    }
    const [west, south, east, north] = turf.bbox(boundary);
    map.fitBounds([west, south, east, north], { padding: 20, maxZoom: 12, duration: 1000 });
  } catch (error) {
    console.error("County lookup failed:", error);
    showNotice("location", "The search for your county failed. Try again later.");
  }
}

function updateZoomLevel() {
  const zoomLevel = /** @type {HTMLElement} */ (document.getElementById("zoom-level"));
  zoomLevel.textContent = `Zoom Level: ${map.getZoom()}`;
}

map.on(mapEvents.home, showUnitedStates);
map.on(mapEvents.located, showCounty);
map.on(mapEvents.locationFailed, (/** @type {import("./mapEvents.js").LocationFailedEvent} */ { message }) => {
  showNotice("location", message);
});
map.on("zoomend", updateZoomLevel);
updateZoomLevel();
keepMapCurrent(map, mapConfig.style.sources);

map.on("load", () => {
  map.addControl(homeControl, "top-left");
  map.addControl(geolocationControl, "top-left");
  map.addControl(
    new maplibregl.NavigationControl({ visualizePitch: true, showZoom: true, showCompass: false }),
    "top-right",
  );
  map.addControl(geocoderControl, "top-right");
  showUnitedStates();
});
