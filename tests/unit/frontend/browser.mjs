// @ts-check
// Browser and map library doubles for the frontend modules.

/** Keep the handlers of window and document events, so that a test can cause an event. */
class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(eventName, listener) {
    this.listeners.set(eventName, listener);
  }

  cause(eventName, event) {
    this.listeners.get(eventName)(event);
  }
}

/** Record map activity and deliver events to registered handlers. */
export class FakeMap {
  constructor({ style } = { style: { sources: {}, layers: [] } }) {
    this.handlers = new Map();
    this.sources = new Map(Object.entries(style.sources));
    this.layers = style.layers.map(({ id }) => id);
    this.fired = [];
    this.fittedBounds = [];
    this.controls = [];
    this.zoom = 5;
    this.reloadedSources = [];
    this.reloadedGlyphs = [];
  }

  getSource(sourceId) {
    return this.sources.get(sourceId);
  }

  removeSource(sourceId) {
    this.sources.delete(sourceId);
  }

  addSource(sourceId, source) {
    this.sources.set(sourceId, source);
    this.reloadedSources.push(sourceId);
  }

  getLayer(layerId) {
    return this.layers.find((id) => id === layerId);
  }

  removeLayer(layerId) {
    this.layers.splice(this.layers.indexOf(layerId), 1);
  }

  addLayer({ id }, layerAbove) {
    this.layers.splice(layerAbove ? this.layers.indexOf(layerAbove) : this.layers.length, 0, id);
  }

  setGlyphs(glyphs) {
    this.reloadedGlyphs.push(glyphs);
  }

  getCenter() {
    return { lng: 0, lat: 0 };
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
export function installBrowser({ serviceOrigin = "/" } = {}) {
  const elements = { "zoom-level": { textContent: "" }, notice: { textContent: "", hidden: true } };
  const page = Object.assign(new FakeEventTarget(), { location: { origin: "https://map.test" } });
  const view = Object.assign(new FakeEventTarget(), {
    createElement, getElementById: (id) => elements[id], visibilityState: "visible",
    querySelector: (selector) => (selector === 'meta[name="service-origin"]' ? { content: serviceOrigin } : null),
  });
  const browser = {
    map: null, page, view, zoomLabel: elements["zoom-level"], notice: elements.notice, geocoderOptions: null,
    geocoderHandlers: new Map(), geolocation: {},
  };
  const globals = {
    window: page,
    document: view,
    navigator: { geolocation: browser.geolocation },
    maplibregl: {
      Map: class extends FakeMap {
        constructor(options) {
          super(options);
          browser.map = this;
        }
      },
      NavigationControl: class {},
      MercatorCoordinate: { fromLngLat: () => ({ x: 0.5, y: 0.25 }) },
    },
    MaplibreGeocoder: class {
      constructor(options) {
        browser.geocoderOptions = options;
      }

      on(eventName, handler) {
        browser.geocoderHandlers.set(eventName, handler);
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
    return { ok: answer.status === undefined, status: answer.status ?? 200, json: async () => JSON.parse(answer.text ?? JSON.stringify(answer)) };
  });
  return requests;
}
