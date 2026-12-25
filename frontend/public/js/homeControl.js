// @ts-check
import { mapEvents } from "./mapEvents.js";

/** A button that returns to the whole United States. */
class HomeControl {
  /** @param {import("maplibre-gl").Map} map */
  onAdd(map) {
    this.container = document.createElement("div");
    this.container.className = "maplibregl-ctrl maplibregl-ctrl-group";
    this.container.innerHTML = `
      <button type="button" class="maplibre-gl-home" aria-label="Show the United States">
        <i class="fas fa-home" aria-hidden="true"></i>
      </button>`;
    const button = /** @type {HTMLButtonElement} */ (this.container.querySelector("button"));
    button.onclick = () => {
      map.fire(mapEvents.home);
    };
    return this.container;
  }

  onRemove() {
    this.container?.parentNode?.removeChild(this.container);
  }
}

export const homeControl = new HomeControl();
