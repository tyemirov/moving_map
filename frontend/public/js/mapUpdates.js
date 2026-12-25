// @ts-check
import { maplibregl } from "./libraries.js";
import { clearNotice, showNotice } from "./notice.js";

const RETRY_DELAY = 30_000;
const LOAD_FAILURE = "Part of the map did not load. The map tries again automatically.";
// pg_tileserv stops a slow request after 35 seconds.
const CHECK_TIMEOUT = 40_000;

/** @typedef {import("maplibre-gl").StyleSpecification} Style */

/**
 * Load the map again after a failure, after a reconnection, and when the user returns to the page.
 * @param {import("maplibre-gl").Map} map
 * @param {Style} style
 */
export function keepMapCurrent(map, { sources, layers, glyphs }) {
  // The basemap changes too rarely to load it again at each return.
  const dataSources = Object.keys(sources).filter((sourceId) => sources[sourceId].type === "vector");
  /** @type {Map<string, string>} The address of the last failed tile or font of each source. */
  const failedTiles = new Map();
  /** @type {Set<string>} */
  const checkedSources = new Set();
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let retry;

  /**
   * Return the address of the tile in the center of the view.
   * @param {string} sourceId
   */
  function centerTile(sourceId) {
    const { x, y } = maplibregl.MercatorCoordinate.fromLngLat(map.getCenter());
    const { tiles: [tileUrl], minzoom = 0 } = /** @type {{ tiles: string[], minzoom?: number }} */ (sources[sourceId]);
    const zoom = Math.max(minzoom, Math.floor(map.getZoom()));
    const tiles = 2 ** zoom;
    return tileUrl
      .replace("{z}", String(zoom))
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
    // MapLibre never requests a failed font again until the font address is set.
    if (glyphs && ownLayers.some(({ type }) => type === "symbol")) map.setGlyphs(glyphs);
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
    const tileUrl = failedTiles.get(sourceId) ?? centerTile(sourceId);
    try {
      const response = await fetch(tileUrl, { cache: "no-store", signal: AbortSignal.timeout(CHECK_TIMEOUT) });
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
    // The return to the page causes the next reload.
    if (document.visibilityState !== "visible") return;
    for (const sourceId of new Set([...sourceIds, ...failedTiles.keys()])) refresh(sourceId);
  }

  map.on("error", (/** @type {{ error: Error & { url?: string }, sourceId?: string }} */ { error, sourceId }) => {
    console.error("Map error:", error);
    if (sourceId) reportFailure(sourceId, error.url ?? centerTile(sourceId));
  });
  window.addEventListener("online", () => reload(dataSources));
  document.addEventListener("visibilitychange", () => reload(dataSources));
}
