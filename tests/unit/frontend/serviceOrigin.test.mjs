// @ts-check
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { installBrowser } from "./browser.mjs";

installBrowser({ serviceOrigin: "https://services.test" });
const { mapConfig, config } = await import("../../../frontend/public/js/mapConfig.js");

test("the page can use services on another host", () => {
  const { sources, glyphs } = mapConfig.style;
  assert.ok(sources["public.us_counties"].tiles[0].startsWith("https://services.test/pg_tileserv/"));
  assert.ok(glyphs.startsWith("https://services.test/tileserver/"));
  assert.equal(config.nominatimServer.url, "https://services.test/nominatim/");
});

test("the local page uses its own server", () => {
  const page = readFileSync(new URL("../../../frontend/public/index.html", import.meta.url), "utf8");
  assert.match(page, /<meta name="service-origin" content="\/" \/>/);
});
