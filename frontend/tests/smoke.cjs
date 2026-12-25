const assert = require('node:assert/strict');
const path = require('node:path');
const { VectorTile } = require('@mapbox/vector-tile');
const Pbf = require('pbf');
const { chromium } = require('playwright');

const origin = new URL(process.argv[2]).origin;
const location = { latitude: 39.5, longitude: -98.5 };
const weatherPath = '/pg_tileserv/public.weather_station_days/12/927/1558.pbf';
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

async function checkOtherOrigin() {
    // A repeated header arrives as "*, *", which browsers refuse.
    for (const url of [weatherPath, '/tileserver/fonts/NotoSans-Regular/0-255.pbf', '/nominatim/status']) {
        const response = await fetch(origin + url, {
            headers: { Origin: 'https://page.test' }, signal: AbortSignal.timeout(15_000),
        });
        assert.equal(response.status, 200, url);
        assert.equal(response.headers.get('access-control-allow-origin'), '*', url);
    }
}

async function checkTiles() {
    const county = await readTile('/tileserver/data/us-counties/4/3/6.pbf', 'us_counties');
    assert.equal(county.properties.namelsad, 'Fixture County');
    const glyphs = await get('/tileserver/fonts/NotoSans-Regular/0-255.pbf');
    assert.ok((await glyphs.arrayBuffer()).byteLength > 0);
    const weather = await readTile(weatherPath, 'public.weather_station_days');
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
        ['https://unpkg.com/@turf/turf@7.5.1/turf.min.js', '@turf/turf/turf.min.js'],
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
    await page.getByRole('button', { name: 'Show the United States' }).click();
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

async function checkSearchFailure(page) {
    const answers = [
        [{ status: 502, body: 'unavailable' }, 'There was an error reaching the server'],
        [{ json: { type: 'FeatureCollection', features: [] } }, 'No results found'],
    ];
    const input = page.getByPlaceholder('Search for a place');
    for (const [answer, message] of answers) {
        await page.route('**/nominatim/search?**', route => route.fulfill(answer), { times: 1 });
        await input.fill(message);
        await input.press('Enter');
        await page.getByText(message, { exact: true }).waitFor();
    }
}

async function checkLocationFailure(page) {
    await page.getByRole('button', { name: 'Use my location' }).click();
    const alert = page.getByRole('alert').filter({ hasText: 'Allow this page to use your location' });
    await alert.waitFor();
}

/** Record the responses to matching requests, and wait until no request is active. */
function watchRequests(page, matches) {
    const responses = [];
    let active = 0;
    const isWatched = request => matches(new URL(request.url()));
    page.on('request', request => { if (isWatched(request)) active += 1; });
    page.on('response', response => { if (isWatched(response.request())) responses.push(response); });
    for (const event of ['requestfinished', 'requestfailed']) {
        page.on(event, request => { if (isWatched(request)) active -= 1; });
    }
    return {
        async settle() {
            for (let quiet = 0; quiet < 10; quiet = active === 0 ? quiet + 1 : 0) await page.waitForTimeout(100);
            return responses.splice(0).map(response => response.status());
        },
    };
}

const refuse = route => route.fulfill({ status: 502, body: 'unavailable' });

function returnToPage(page) {
    return page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
}

async function checkFontRecovery(page) {
    const fonts = '**/tileserver/fonts/**';
    const failure = page.getByText('Part of the map did not load.');
    const requests = watchRequests(page, url => url.pathname.startsWith('/tileserver/fonts/'));
    await page.route(fonts, refuse);
    await search(page, 'Fixtureville');
    await page.locator('.maplibregl-ctrl-geocoder .suggestions li').first().click();
    await waitForZoom(page, 8, 13);
    await failure.waitFor();
    await page.unroute(fonts, refuse);
    await requests.settle();

    await returnToPage(page);
    // One request checks the server. The next one loads the font for the labels.
    assert.deepEqual(await requests.settle(), [200, 200]);
    assert.equal(await failure.isVisible(), false);
    await home(page);
}

async function checkMapUpdates(page) {
    const failure = page.getByText('Part of the map did not load.');
    const zoomIn = page.getByRole('button', { name: 'Zoom in' });
    const countyTiles = '**/pg_tileserv/public.us_counties/**';
    const isBasemapTile = url => url.hostname.endsWith('.basemaps.cartocdn.com');
    const counties = watchRequests(page, url => url.pathname.startsWith('/pg_tileserv/public.us_counties/'));
    const basemap = watchRequests(page, isBasemapTile);
    // The first view of the United States is below the lowest zoom level of the layers.
    await zoomIn.click();
    await waitForZoom(page, 4.1, 13);
    await counties.settle();

    await page.route(countyTiles, refuse);
    await page.route(isBasemapTile, refuse);
    // The page opens at zoom level 5, so the basemap needs new tiles only at the next level.
    await zoomIn.click();
    await waitForZoom(page, 5.1, 13);
    await zoomIn.click();
    await waitForZoom(page, 6.1, 13);
    await failure.waitFor();
    await counties.settle();
    await basemap.settle();
    await returnToPage(page);
    // Only the check of the server runs, so the map keeps the tiles that it has.
    assert.deepEqual(await counties.settle(), [502]);
    assert.deepEqual(await basemap.settle(), [502]);
    assert.ok(await failure.isVisible());

    await page.unroute(countyTiles, refuse);
    await page.unroute(isBasemapTile, refuse);
    await page.context().setOffline(true);
    await page.context().setOffline(false);
    await failure.waitFor({ state: 'hidden' });
    for (const statuses of [await counties.settle(), await basemap.settle()]) {
        assert.ok(statuses.length > 1 && statuses.every(status => status === 200), String(statuses));
    }

    await returnToPage(page);
    assert.ok((await counties.settle()).length > 1);
}

async function checkFailures(browser) {
    // Without the geolocation permission, Chromium refuses the location.
    const page = await browser.newPage({ ignoreHTTPSErrors: true, viewport: { width: 1100, height: 750 } });
    page.setDefaultTimeout(25_000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await loadMap(page);
    await checkSearchFailure(page);
    await checkLocationFailure(page);
    await checkFontRecovery(page);
    await checkMapUpdates(page);
    assert.deepEqual(errors, []);
    await page.close();
    console.log('Chromium showed search and location failures and loaded the map again after a reconnection and a return.');
}

async function main() {
    await checkTiles();
    await checkOtherOrigin();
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
        await checkFailures(browser);
    } finally {
        await browser.close();
    }
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
