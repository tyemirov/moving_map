// @ts-check
// Browser and map library doubles for the frontend modules.

/** Record map activity and deliver events to registered handlers. */
export class FakeMap {
  constructor() {
    this.handlers = new Map();
    this.fired = [];
    this.fittedBounds = [];
    this.controls = [];
    this.zoom = 5;
  }

  on(eventName, handler) {
    this.handlers.set(eventName, handler);
  }

  fire(eventName, payload) {
    this.fired.push({ eventName, payload });
    return this.handlers.get(eventName)?.(payload);
  }

  fitBounds(bounds, options) {
    this.fittedBounds.push({ bounds, options });
  }

  addControl(control, position) {
    this.controls.push({ control, position });
  }

  getZoom() {
    return this.zoom;
  }
}

function createElement() {
  const button = { onclick: null, disabled: false };
  const element = {
    className: "",
    innerHTML: "",
    querySelector: () => button,
    parentNode: { removed: [], removeChild(child) { this.removed.push(child); } },
  };
  return element;
}

/** Install the globals that index.html supplies. */
export function installBrowser() {
  const browser = { map: null, zoomLabel: { textContent: "" }, geocoderOptions: null, geolocation: {} };
  const globals = {
    window: { location: { origin: "https://map.test" } },
    document: { createElement, getElementById: () => browser.zoomLabel },
    navigator: { geolocation: browser.geolocation },
    maplibregl: {
      Map: class extends FakeMap {
        constructor(options) {
          super();
          this.options = options;
          browser.map = this;
        }
      },
      NavigationControl: class {},
    },
    MaplibreGeocoder: class {
      constructor(options) {
        browser.geocoderOptions = options;
      }
    },
    turf: { bbox: (geometry) => geometry.bounds },
  };
  for (const [name, value] of Object.entries(globals)) {
    Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  }
  return browser;
}

/** Answer fetch calls by endpoint name and record the requested URLs. */
export function stubFetch(testContext, answers) {
  const requests = [];
  testContext.mock.method(globalThis, "fetch", async (url) => {
    requests.push(new URL(url));
    const answer = answers[new URL(url).pathname.split("/").at(-1)];
    return { ok: answer.status === undefined, status: answer.status ?? 200, json: async () => answer };
  });
  return requests;
}
