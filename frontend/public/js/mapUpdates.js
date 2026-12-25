// @ts-check
import { maplibregl } from "./libraries.js";
import { clearNotice, showNotice } from "./notice.js";

const RETRY_DELAY = 30_000;
const LOAD_FAILURE = "Part of the map did not load. The map tries again automatically.";
// A tile at this zoom level is small, and every source has one.
const SAMPLE_ZOOM = 12;

/** @typedef {import("maplibre-gl").StyleSpecification} Style */

/**
 * Load the map again after a failure, after a reconnection, and when the user returns to the page.
 * @param {import("maplibre-gl").Map} map
 * @param {Style} style
 */
export function keepMapCurrent(map, { sources, layers }) {
  // The basemap changes too rarely to load it again at each return.
  const dataSources = Object.keys(sources).filter((sourceId) => sources[sourceId].type === "vector");
  /** @type {Map<string, string>} The address of the last failed tile of each source. */
  const failedTiles = new Map();
  /** @type {Set<string>} */
  const checkedSources = new Set();
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let retry;

  /** @param {string} sourceId */
  function sampleTile(sourceId) {
    const { x, y } = maplibregl.MercatorCoordinate.fromLngLat(map.getCenter());
    const [tileUrl] = /** @type {{ tiles: string[] }} */ (sources[sourceId]).tiles;
    const tiles = 2 ** SAMPLE_ZOOM;
    return tileUrl
      .replace("{z}", String(SAMPLE_ZOOM))
      .replace("{x}", String(Math.floor(x * tiles)))
      .replace("{y}", String(Math.floor(y * tiles)));
  }

  /**
   * @param {string} sourceId
   * @param {string} tileUrl
   */
  function reportFailure(sourceId, tileUrl) {
    failedTiles.set(sourceId, tileUrl);
    showNotice("map", LOAD_FAILURE);
    retry ??= setTimeout(() => reload([]), RETRY_DELAY);
  }

  /**
   * Replace a source and its layers. MapLibre then requests every visible tile, including the failed ones.
   * @param {string} sourceId
   */
  function replaceSource(sourceId) {
    const ownLayers = layers.filter((layer) => "source" in layer && layer.source === sourceId);
    for (const { id } of ownLayers) map.removeLayer(id);
    map.removeSource(sourceId);
    map.addSource(sourceId, sources[sourceId]);
    for (const layer of ownLayers) {
      const layerAbove = layers.slice(layers.indexOf(layer) + 1).find(({ id }) => map.getLayer(id));
      map.addLayer(layer, layerAbove?.id);
    }
  }

  /**
   * Load a source again after its server answers. Until then, the map keeps the tiles that it has.
   * @param {string} sourceId
   */
  async function refresh(sourceId) {
    if (checkedSources.has(sourceId) || !map.getSource(sourceId)) return;
    checkedSources.add(sourceId);
    const tileUrl = failedTiles.get(sourceId) ?? sampleTile(sourceId);
    try {
      const response = await fetch(tileUrl, { cache: "no-store" });
      if (!response.ok) throw new Error(`${tileUrl} returned HTTP ${response.status}`);
    } catch (error) {
      console.error("Map error:", error);
      reportFailure(sourceId, tileUrl);
      return;
    } finally {
      checkedSources.delete(sourceId);
    }
    failedTiles.delete(sourceId);
    if (failedTiles.size === 0) clearNotice("map");
    replaceSource(sourceId);
  }

  /** @param {string[]} sourceIds */
  function reload(sourceIds) {
    clearTimeout(retry);
    retry = undefined;
    // The reconnection or the return to the page causes the next reload.
    if (!navigator.onLine || document.visibilityState !== "visible") return;
    for (const sourceId of new Set([...sourceIds, ...failedTiles.keys()])) refresh(sourceId);
  }

  map.on("error", (/** @type {{ error: Error & { url?: string }, sourceId?: string }} */ { error, sourceId }) => {
    console.error("Map error:", error);
    if (sourceId) reportFailure(sourceId, error.url ?? sampleTile(sourceId));
  });
  window.addEventListener("online", () => reload(dataSources));
  document.addEventListener("visibilitychange", () => reload(dataSources));
}
