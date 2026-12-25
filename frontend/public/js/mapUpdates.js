// @ts-check
import { clearNotice, showNotice } from "./notice.js";

const RETRY_DELAY = 30_000;
const LOAD_FAILURE = "Part of the map did not load. The map tries again automatically.";

/**
 * Reload the map after a failure, after a reconnection, and when the user returns to the page.
 * @param {import("maplibre-gl").Map} map
 * @param {import("maplibre-gl").StyleSpecification["sources"]} sources
 */
export function keepMapCurrent(map, sources) {
  const allSources = Object.keys(sources);
  // The basemap changes too rarely to load it again at each return.
  const dataSources = allSources.filter((sourceId) => sources[sourceId].type === "vector");
  /** @type {Set<string>} */
  const failedSources = new Set();
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let retry;

  /** @param {string[]} sourceIds */
  function reload(sourceIds) {
    const reloaded = new Set([...sourceIds, ...failedSources]);
    clearTimeout(retry);
    retry = undefined;
    failedSources.clear();
    clearNotice("map");
    for (const sourceId of reloaded) {
      const source = /** @type {import("maplibre-gl").VectorTileSource | undefined} */ (map.getSource(sourceId));
      // Setting the same address again requests every visible tile, including the failed ones.
      if (source) source.setTiles([...source.tiles]);
    }
  }

  map.on("error", (/** @type {{ error: Error, sourceId?: string }} */ { error, sourceId }) => {
    console.error("Map error:", error);
    if (!sourceId) return;
    failedSources.add(sourceId);
    showNotice("map", LOAD_FAILURE);
    retry ??= setTimeout(() => reload([]), RETRY_DELAY);
  });
  window.addEventListener("online", () => reload(allSources));
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") reload(dataSources);
  });
}
