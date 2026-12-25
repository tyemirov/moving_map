// @ts-check
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { FakeMap, installBrowser, stubFetch } from "./browser.mjs";

const browser = installBrowser();
const modules = "../../../frontend/public/js/";
const { mapConfig, config } = await import(`${modules}mapConfig.js`);
const { findCounty, findCountyBoundary, searchPlaces } = await import(`${modules}nominatim.js`);
const { homeControl } = await import(`${modules}homeControl.js`);
const { geolocationControl } = await import(`${modules}geolocationControl.js`);
await import(`${modules}app.js`);
const { map } = browser;
const { forwardGeocode } = browser.geocoderOptions;
const frontend = new URL("../../../frontend/", import.meta.url);
const position = { coords: { latitude: 39.5, longitude: -98.5 } };

test("every map layer uses a declared source on the page origin", () => {
  const { sources, layers } = mapConfig.style;
  for (const layer of layers) assert.ok(sources[layer.source], layer.id);
  assert.ok(sources["public.us_counties"].tiles[0].startsWith("https://map.test/pg_tileserv/"));
});

test("a place search encodes its name", async (testContext) => {
  const requests = stubFetch(testContext, { search: { features: [] } });
  await searchPlaces("A&B #1");
  assert.equal(requests[0].origin + requests[0].pathname, "https://map.test/nominatim/search");
  assert.equal(requests[0].searchParams.get("q"), "A&B #1");
  assert.equal(requests[0].searchParams.get("format"), "geojson");
});

for (const [description, answer, message] of [
  ["a refused request", { status: 503 }, /Nominatim search returned HTTP 503/],
  ["text instead of JSON", { text: "maintenance" }, /Nominatim search returned invalid JSON/],
  ["another shape", { places: [] }, /Nominatim search returned a response without features/],
  ["an unknown error", { error: "Database failure" }, /Nominatim search returned a response without features/],
]) {
  test(`a place search fails after ${description}`, async (testContext) => {
    stubFetch(testContext, { search: answer });
    await assert.rejects(forwardGeocode({ query: "place" }), message);
  });
}

test("a search without results is not a failure", async (testContext) => {
  stubFetch(testContext, { search: { features: [] } });
  assert.deepEqual((await forwardGeocode({ query: "nowhere" })).features, []);
});

test("a failed search is logged", (testContext) => {
  const log = testContext.mock.method(console, "error", () => {});
  const error = new Error("Nominatim search returned HTTP 503");
  browser.geocoderHandlers.get("error")({ error });
  assert.deepEqual(log.mock.calls[0].arguments, ["Place search failed:", error]);
});

test("search results use the box center or the point, and skip unusable places", async (testContext) => {
  const point = { type: "Point", coordinates: [-90, 40] };
  stubFetch(testContext, {
    search: {
      features: [
        { bbox: [-100, 30, -90, 40], properties: { display_name: "Box" } },
        { geometry: point, properties: { display_name: "Point" } },
        { geometry: null, properties: { display_name: "No location" } },
        { geometry: { type: "Point", coordinates: ["west", 40] }, properties: { display_name: "No number" } },
        { geometry: { type: "Point" }, properties: { display_name: "No coordinates" } },
        { geometry: point, properties: {} },
      ],
    },
  });
  const { features } = await forwardGeocode({ query: "place" });
  assert.deepEqual(
    features.map(({ place_name, center }) => [place_name, center]),
    [["Box", [-95, 35]], ["Point", [-90, 40]]],
  );
});

test("a position outside every place has no county", async (testContext) => {
  stubFetch(testContext, { reverse: { error: "Unable to geocode" } });
  assert.equal(await findCounty(position.coords), null);
});

test("a county without a shape has no boundary", async (testContext) => {
  stubFetch(testContext, { search: { features: [{ geometry: null }] } });
  assert.equal(await findCountyBoundary({ county: "Fixture", state: "Kansas" }), null);
});

test("the map opens on the United States with its controls", () => {
  map.fire("load");
  assert.equal(map.controls.length, 4);
  assert.deepEqual(map.fittedBounds.at(-1).bounds, config.usBounds);
});

test("the zoom label follows the map", () => {
  map.zoom = 7;
  map.fire("zoomend");
  assert.equal(browser.zoomLabel.textContent, "Zoom Level: 7");
});

test("the home button has a name and returns to the United States", () => {
  const container = homeControl.onAdd(map);
  assert.match(container.innerHTML, /<button type="button"[^>]* aria-label="Show the United States">/);
  const fittedBefore = map.fittedBounds.length;
  container.querySelector("button").onclick();
  assert.equal(map.fittedBounds.length, fittedBefore + 1);
  homeControl.onRemove();
  assert.deepEqual(container.parentNode.removed, [container]);
});

test("a located user sees the surrounding county", async (testContext) => {
  const requests = stubFetch(testContext, {
    reverse: { features: [{ properties: { address: { county: "Fixture", state: "Kansas" } } }] },
    search: { features: [{ geometry: { coordinates: [], bounds: [-99, 39, -98, 40] } }] },
  });
  await map.fire("geolocationSuccess", position);
  assert.equal(requests[1].searchParams.get("county"), "Fixture");
  assert.deepEqual(map.fittedBounds.at(-1).bounds, [-99, 39, -98, 40]);
  assert.equal(browser.notice.hidden, true);
});

test("a location without a county leaves the view unchanged and tells the user", async (testContext) => {
  const requests = stubFetch(testContext, { reverse: { features: [] } });
  const fittedBefore = map.fittedBounds.length;
  await map.fire("geolocationSuccess", position);
  assert.equal(requests.length, 1);
  assert.equal(map.fittedBounds.length, fittedBefore);
  assert.equal(browser.notice.hidden, false);
  assert.equal(browser.notice.textContent, "No county was found at your location.");
});

test("a failed county lookup tells the user", async (testContext) => {
  testContext.mock.method(console, "error", () => {});
  stubFetch(testContext, { reverse: { status: 502 } });
  await map.fire("geolocationSuccess", position);
  assert.equal(browser.notice.textContent, "The search for your county failed. Try again later.");
});

test("the location button reports success, failure, and missing support", () => {
  const controlMap = new FakeMap();
  const container = geolocationControl.onAdd(controlMap);
  const button = container.querySelector("button");
  browser.geolocation.getCurrentPosition = (succeed) => {
    assert.equal(button.disabled, true);
    succeed(position);
  };
  button.onclick();
  for (const code of [1, 2, 3, 99]) {
    browser.geolocation.getCurrentPosition = (_succeed, fail) => fail({ code });
    button.onclick();
  }
  const { navigator } = globalThis;
  globalThis.navigator = /** @type {any} */ ({});
  button.onclick();
  globalThis.navigator = navigator;

  const [located, ...failures] = controlMap.fired;
  assert.deepEqual(located, { eventName: "geolocationSuccess", payload: position });
  assert.ok(failures.every(({ eventName }) => eventName === "geolocationError"));
  assert.deepEqual(failures.map(({ payload }) => payload.message), [
    "Allow this page to use your location, then try again.",
    "Your location is not available. Try again later.",
    "Finding your location took too long. Try again.",
    "Your location is not available. Try again later.",
    "This browser cannot find your location.",
  ]);
  assert.equal(button.disabled, false);
  geolocationControl.onRemove();
});

test("a location failure is visible until the next attempt succeeds", async (testContext) => {
  map.fire("geolocationError", { message: "Denied" });
  assert.deepEqual([browser.notice.hidden, browser.notice.textContent], [false, "Denied"]);
  stubFetch(testContext, {
    reverse: { features: [{ properties: { address: { county: "Fixture", state: "Kansas" } } }] },
    search: { features: [{ geometry: { coordinates: [], bounds: [-99, 39, -98, 40] } }] },
  });
  await map.fire("geolocationSuccess", position);
  assert.deepEqual([browser.notice.hidden, browser.notice.textContent], [true, ""]);
});

const dataSources = ["public.us_counties", "public.us_counties_centroid", "public.weather_station_days"];

function reloadedAfter(action) {
  map.reloadedSources = [];
  action();
  return map.reloadedSources.toSorted();
}

test("a reconnection reloads every source", () => {
  assert.deepEqual(reloadedAfter(() => browser.page.cause("online")), ["carto-light", ...dataSources]);
});

test("a return to the page reloads the data layers", () => {
  browser.view.visibilityState = "hidden";
  assert.deepEqual(reloadedAfter(() => browser.view.cause("visibilitychange")), []);
  browser.view.visibilityState = "visible";
  assert.deepEqual(reloadedAfter(() => browser.view.cause("visibilitychange")), dataSources);
});

test("a source that did not load is reported and loads again by itself", (testContext) => {
  testContext.mock.timers.enable({ apis: ["setTimeout"] });
  testContext.mock.method(console, "error", () => {});
  const failure = { error: new Error("Bad Gateway"), sourceId: "public.us_counties" };
  map.fire("error", failure);
  map.fire("error", failure);
  assert.match(browser.notice.textContent, /^Part of the map did not load/);
  assert.deepEqual(reloadedAfter(() => testContext.mock.timers.tick(29_999)), []);
  assert.deepEqual(reloadedAfter(() => testContext.mock.timers.tick(1)), ["public.us_counties"]);
  assert.equal(browser.notice.hidden, true);
  assert.deepEqual(reloadedAfter(() => testContext.mock.timers.tick(60_000)), []);
});

test("a return to the page replaces the waiting reload", (testContext) => {
  testContext.mock.timers.enable({ apis: ["setTimeout"] });
  testContext.mock.method(console, "error", () => {});
  map.fire("error", { error: new Error("Offline"), sourceId: "carto-light" });
  assert.deepEqual(
    reloadedAfter(() => browser.view.cause("visibilitychange")), ["carto-light", ...dataSources],
  );
  assert.deepEqual(reloadedAfter(() => testContext.mock.timers.tick(60_000)), []);
});

test("a map error without a source is only logged", (testContext) => {
  const log = testContext.mock.method(console, "error", () => {});
  map.fire("error", { error: new Error("Style") });
  assert.equal(log.mock.callCount(), 1);
  assert.equal(browser.notice.hidden, true);
});

test("the page loads the library versions that the lockfile names", () => {
  const { packages } = JSON.parse(readFileSync(new URL("package-lock.json", frontend), "utf8"));
  const page = readFileSync(new URL("public/index.html", frontend), "utf8");
  for (const library of ["maplibre-gl", "@maplibre/maplibre-gl-geocoder", "@turf/turf"]) {
    const versions = [...page.matchAll(new RegExp(`/${library}@([^/]+)/`, "g"))].map(([, version]) => version);
    assert.ok(versions.length > 0, library);
    assert.deepEqual(new Set(versions), new Set([packages[`node_modules/${library}`].version]));
  }
  for (const [, address] of page.matchAll(/(?:src|href)="(https:[^"]+)"/g)) {
    assert.match(address, /@\d+\.\d+\.\d+\/|\/\d+\.\d+\.\d+[^/]*\//, `${address} has no version`);
  }
});
