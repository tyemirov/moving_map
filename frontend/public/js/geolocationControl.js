// @ts-check
import { mapEvents } from "./mapEvents.js";

const NOT_SUPPORTED = "This browser cannot find your location.";
const POSITION_UNAVAILABLE = "Your location is not available. Try again later.";
// The numbers are the codes of GeolocationPositionError.
const FAILURES = new Map([
  [1, "Allow this page to use your location, then try again."],
  [2, POSITION_UNAVAILABLE],
  [3, "Finding your location took too long. Try again."],
]);

/** A button that finds the user and reports the result through the map. */
class GeolocationControl {
  /** @param {import("maplibre-gl").Map} map */
  onAdd(map) {
    this.container = document.createElement("div");
    this.container.className = "maplibregl-ctrl maplibregl-ctrl-group";
    this.container.innerHTML = `
      <button type="button" class="maplibre-gl-home" aria-label="Use my location">
        <i class="fas fa-location-arrow" aria-hidden="true"></i>
      </button>`;
    const button = /** @type {HTMLButtonElement} */ (this.container.querySelector("button"));
    button.onclick = () => locate(map, button);
    return this.container;
  }

  onRemove() {
    this.container?.parentNode?.removeChild(this.container);
  }
}

/**
 * @param {import("maplibre-gl").Map} map
 * @param {HTMLButtonElement} button
 */
function locate(map, button) {
  map.fire(mapEvents.locating);
  if (!navigator.geolocation) {
    map.fire(mapEvents.locationFailed, { message: NOT_SUPPORTED });
    return;
  }
  button.disabled = true;
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      button.disabled = false;
      const { latitude, longitude } = coords;
      map.fire(mapEvents.located, { coords: { latitude, longitude } });
    },
    ({ code }) => {
      button.disabled = false;
      map.fire(mapEvents.locationFailed, { message: FAILURES.get(code) ?? POSITION_UNAVAILABLE });
    },
    { timeout: 30000, enableHighAccuracy: true, maximumAge: 75000 },
  );
}

export const geolocationControl = new GeolocationControl();
