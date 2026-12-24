// @ts-check
import assert from "node:assert/strict";
import test from "node:test";
import { FakeMap, installBrowser, stubFetch } from "./browser.mjs";

const browser = installBrowser();
const modules = "../../../frontend/public/js/";
const { mapConfig, config } = await import(`${modules}mapConfig.js`);
const { requestNominatim } = await import(`${modules}nominatim.js`);
const { homeControl } = await import(`${modules}homeControl.js`);
const { geolocationControl } = await import(`${modules}geolocationControl.js`);
await import(`${modules}app.js`);
const { map } = browser;
const { forwardGeocode } = browser.geocoderOptions;
const position = { coords: { latitude: 39.5, longitude: -98.5 } };

test("every map layer uses a declared source on the page origin", () => {
  const { sources, layers } = mapConfig.style;
  for (const layer of layers) assert.ok(sources[layer.source], layer.id);
  assert.ok(sources["public.us_counties"].tiles[0].startsWith("https://map.test/pg_tileserv/"));
});

test("a geocoding request encodes its parameters", async (testContext) => {
  const requests = stubFetch(testContext, { search: { features: [] } });
  await requestNominatim("search", { q: "A&B #1" });
  assert.equal(requests[0].origin + requests[0].pathname, "https://map.test/nominatim/search");
  assert.equal(requests[0].searchParams.get("q"), "A&B #1");
});

test("a failed geocoding request names the endpoint and status", async (testContext) => {
  stubFetch(testContext, { reverse: { status: 503 } });
  await assert.rejects(requestNominatim("reverse", {}), /Nominatim reverse returned HTTP 503/);
});

test("search results use the box center or the point, and skip unusable places", async (testContext) => {
  const point = { type: "Point", coordinates: [-90, 40] };
  stubFetch(testContext, {
    search: {
      features: [
        { bbox: [-100, 30, -90, 40], properties: { display_name: "Box" } },
        { geometry: point, properties: { display_name: "Point" } },
        { geometry: null, properties: { display_name: "No location" } },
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

test("the home button returns to the United States", (testContext) => {
  testContext.mock.method(console, "log", () => {});
  const container = homeControl.onAdd(map);
  const fittedBefore = map.fittedBounds.length;
  container.querySelector("button").onclick();
  assert.equal(map.fittedBounds.length, fittedBefore + 1);
  homeControl.onRemove();
  assert.deepEqual(container.parentNode.removed, [container]);
});

test("a located user sees the surrounding county", async (testContext) => {
  const requests = stubFetch(testContext, {
    reverse: { features: [{ properties: { address: { county: "Fixture", state: "Kansas" } } }] },
    search: { features: [{ geometry: { bounds: [-99, 39, -98, 40] } }] },
  });
  await geolocationControl.eventHandlers.geolocationSuccess(position);
  assert.equal(requests[1].searchParams.get("county"), "Fixture");
  assert.deepEqual(map.fittedBounds.at(-1).bounds, [-99, 39, -98, 40]);
});

test("a location without a county leaves the view unchanged", async (testContext) => {
  const requests = stubFetch(testContext, { reverse: { features: [] } });
  const fittedBefore = map.fittedBounds.length;
  await geolocationControl.eventHandlers.geolocationSuccess(position);
  assert.equal(requests.length, 1);
  assert.equal(map.fittedBounds.length, fittedBefore);
});

test("the location button reports success, failure, and missing support", (testContext) => {
  testContext.mock.method(console, "error", () => {});
  const controlMap = new FakeMap();
  const received = [];
  const container = geolocationControl.onAdd(controlMap);
  const button = container.querySelector("button");
  geolocationControl.on("geolocationSuccess", (located) => received.push(located));
  geolocationControl.on("geolocationError", (failure) => received.push(failure));

  browser.geolocation.getCurrentPosition = (succeed) => {
    assert.equal(button.disabled, true);
    succeed(position);
  };
  button.onclick();
  browser.geolocation.getCurrentPosition = (_succeed, fail) => fail({ message: "Denied" });
  button.onclick();
  globalThis.navigator = /** @type {any} */ ({});
  button.onclick();

  assert.deepEqual(received, [position, { message: "Denied" }, { error: "Geolocation not supported" }]);
  assert.deepEqual(
    controlMap.fired.map(({ eventName }) => eventName),
    ["geolocationSuccess", "geolocationError", "geolocationError"],
  );
  assert.equal(button.disabled, false);
  geolocationControl.off("geolocationError");
  button.onclick();
  assert.equal(received.length, 3);
  geolocationControl.onRemove();
});
