const assert = require('node:assert/strict');
const path = require('node:path');
const { VectorTile } = require('@mapbox/vector-tile');
const Pbf = require('pbf');
const { chromium } = require('playwright');

const origin = new URL(process.argv[2]).origin;
const location = { latitude: 39.5, longitude: -98.5 };
const weatherPath = '/pg_tileserv/public.get_ws_days_by_temp_range/12/927/1558.pbf';
const emptyRasterTile = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR4nGNgAAIAAAUAAXpeqz8AAAAASUVORK5CYII=',
    'base64',
);

async function get(url) {
    const response = await fetch(origin + url, { signal: AbortSignal.timeout(15_000) });
    assert.equal(response.status, 200, url);
    return response;
}

async function readTile(url, layerName) {
    const response = await get(url);
    const tile = new VectorTile(new Pbf(new Uint8Array(await response.arrayBuffer())));
    const layer = tile.layers[layerName];
    assert.ok(layer, `Expected layer ${layerName} from ${url}`);
    assert.equal(layer.length, 1);
    const polygon = layer.feature(0);
    assert.equal(polygon.type, 3);
    return polygon;
}

async function checkTiles() {
    const county = await readTile('/tileserver/data/us-counties/4/3/6.pbf', 'us_counties');
    assert.equal(county.properties.namelsad, 'Fixture County');
    const glyphs = await get('/tileserver/fonts/NotoSans-Regular/0-255.pbf');
    assert.ok((await glyphs.arrayBuffer()).byteLength > 0);
    const weather = await readTile(weatherPath, 'get_ws_days_by_temp_range');
    assert.equal(weather.properties.avg_matching_days_per_year, 2);
    console.log('HTTPS served a county polygon, font glyphs, and the expected weather value.');
}

async function loadMap(page) {
    const dependencies = path.resolve(__dirname, '../node_modules');
    const mapLibre = 'https://unpkg.com/maplibre-gl@4.7.0/dist/';
    const geocoder = 'https://cdn.jsdelivr.net/npm/@maplibre/maplibre-gl-geocoder@1.7.0/dist/';
    const assets = new Map([
        [mapLibre + 'maplibre-gl.js', 'maplibre-gl/dist/maplibre-gl.js'],
        [mapLibre + 'maplibre-gl.css', 'maplibre-gl/dist/maplibre-gl.css'],
        [geocoder + 'maplibre-gl-geocoder.min.js', '@maplibre/maplibre-gl-geocoder/dist/maplibre-gl-geocoder.js'],
        [geocoder + 'maplibre-gl-geocoder.css', '@maplibre/maplibre-gl-geocoder/dist/maplibre-gl-geocoder.css'],
        ['https://unpkg.com/@turf/turf/turf.min.js', '@turf/turf/turf.min.js'],
    ]);
    // Load the actual map libraries from the lockfile and use an offline basemap.
    await page.route(url => url.origin !== origin, route => {
        const url = new URL(route.request().url());
        if (assets.has(url.href)) {
            return route.fulfill({ path: path.join(dependencies, assets.get(url.href)) });
        }
        if (url.hostname.endsWith('.basemaps.cartocdn.com')) {
            return route.fulfill({ body: emptyRasterTile, contentType: 'image/png' });
        }
        if (url.hostname === 'cdnjs.cloudflare.com' && url.pathname.includes('/font-awesome/')) {
            return route.fulfill({ body: '', contentType: 'text/css' });
        }
        return route.abort();
    });
    await Promise.all([
        page.waitForResponse(response => response.url().includes('/pg_tileserv/public.us_counties/')),
        page.goto(origin, { waitUntil: 'domcontentloaded' }),
    ]).then(([response]) => assert.equal(response.status(), 200));
    await page.locator('canvas.maplibregl-canvas').waitFor();
}

async function waitForZoom(page, min, max) {
    await page.waitForFunction(({ min, max }) => {
        const zoom = Number(document.getElementById('zoom-level').textContent.split(':')[1]);
        return zoom >= min && zoom <= max;
    }, { min, max });
}

async function home(page) {
    await page.locator('button:has(.fa-home)').click();
    await waitForZoom(page, 0, 4.01);
}

async function search(page, query) {
    const input = page.getByPlaceholder('Search for a place');
    await input.fill(query);
    const [response] = await Promise.all([
        page.waitForResponse(result => new URL(result.url()).pathname === '/nominatim/search'),
        input.press('Enter'),
    ]);
    assert.equal(response.status(), 200);
    assert.equal(new URL(response.url()).searchParams.get('q'), query);
    return response.json();
}

async function checkBrowser(page) {
    await loadMap(page);
    const results = await search(page, 'Fixtureville');
    assert.match(results.features[0].properties.display_name, /^Fixtureville,/);
    const [weather] = await Promise.all([
        page.waitForResponse(result => new URL(result.url()).pathname === weatherPath),
        page.locator('.maplibregl-ctrl-geocoder .suggestions li').first().click(),
    ]);
    assert.equal(weather.status(), 200);
    await waitForZoom(page, 8, 13);
    await home(page);

    const [reverse, boundary] = await Promise.all([
        page.waitForResponse(result => new URL(result.url()).pathname === '/nominatim/reverse'),
        page.waitForResponse(result => {
            const url = new URL(result.url());
            return url.pathname === '/nominatim/search' && url.searchParams.has('county');
        }),
        page.getByRole('button', { name: 'Use my location' }).click(),
    ]);
    assert.equal(reverse.status(), 200);
    assert.equal(boundary.status(), 200);
    const address = (await reverse.json()).features[0].properties.address;
    assert.equal(address.county, 'Fixture County');
    assert.equal(address.state, 'Fixture State');
    assert.equal((await boundary.json()).features[0].geometry.type, 'Polygon');
    await waitForZoom(page, 8, 13);
    await home(page);
    console.log('Chromium loaded the map, zoomed to a real search result, and fit the county for geolocation.');
}

async function checkGeocodingEdgeCases(page) {
    const query = 'A&B #1';
    await page.route('**/nominatim/search?**', route => route.fulfill({ json: {
        type: 'FeatureCollection',
        features: [
            { type: 'Feature', geometry: null, properties: { display_name: 'Invalid result' } },
            {
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [location.longitude, location.latitude] },
                properties: { display_name: query },
            },
        ],
    } }));
    await search(page, query);
    const suggestion = page.getByText(query, { exact: true });
    await suggestion.waitFor();
    assert.equal(await page.getByText('Invalid result', { exact: true }).count(), 0);
    await suggestion.click();
    await waitForZoom(page, 8, 13);

    await page.route('**/nominatim/reverse?**', route => route.fulfill({
        json: { type: 'FeatureCollection', features: [] },
    }));
    const [reverse] = await Promise.all([
        page.waitForResponse(result => new URL(result.url()).pathname === '/nominatim/reverse'),
        page.getByRole('button', { name: 'Use my location' }).click(),
    ]);
    await reverse.finished();
    await home(page);
    console.log('Chromium handled reserved characters, a missing bounding box, and an empty reverse response.');
}

async function main() {
    await checkTiles();
    const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
    try {
        const page = await browser.newPage({
            ignoreHTTPSErrors: true,
            viewport: { width: 1100, height: 750 },
            geolocation: location,
            permissions: ['geolocation'],
        });
        page.setDefaultTimeout(25_000);
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        page.on('console', message => {
            if (message.type() === 'error' && /^(Map error|Place search failed|County lookup failed):/.test(message.text())) {
                errors.push(message.text());
            }
        });
        await checkBrowser(page);
        await checkGeocodingEdgeCases(page);
        assert.deepEqual(errors, []);
    } finally {
        await browser.close();
    }
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
