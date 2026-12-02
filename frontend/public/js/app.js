import {mapConfig, config} from "./mapConfig.js";
import {homeControl} from "./homeControl.js";
import {geolocationControl} from "./geolocationControl.js";
import {geocoderControl} from "./geocoderControl.js";
import {requestNominatim} from "./nominatim.js";

// The maplibregl variable is provided by the maplibre-gl script loaded in index.html
const map = new maplibregl.Map(mapConfig);

// Handle the 'home' event to define behavior
map.on("home", () => {
    console.log("Home button clicked");
    home(config.usBounds);
});

function home(bounds) {
    map.fitBounds(bounds, {
        padding: 10,
        maxZoom: 4, // Fit the entire US within this zoom level
        duration: 1000,
    });
}

// Initialize NavigationControl control
const navigateControl = new maplibregl.NavigationControl({
    visualizePitch: true,
    showZoom: true,
    showCompass: false,
});

map.on("geolocationError", (e) => {
    console.error("Error obtaining location:", e.error);
});

geolocationControl.on("geolocationSuccess", async ({ coords }) => {
    try {
        const reverse = await requestNominatim("reverse", {
            format: "geojson",
            lat: coords.latitude,
            lon: coords.longitude,
            polygon_geojson: "0",
        });
        const address = reverse.features?.[0]?.properties?.address;
        if (!address?.county || !address.state) return;

        const boundary = await requestNominatim("search", {
            format: "geojson",
            county: address.county,
            state: address.state,
            polygon_geojson: "1",
            limit: "1",
        });
        const geometry = boundary.features?.[0]?.geometry;
        if (geometry) {
            map.fitBounds(turf.bbox(geometry), {
                padding: 20,
                maxZoom: 12,
                duration: 1000,
            });
        }
    } catch (error) {
        console.error("County lookup failed:", error);
    }
});

// Update zoom level display
function updateZoomLevel() {
    document.getElementById('zoom-level').textContent = `Zoom Level: ${map.getZoom()}`;
}

map.on('zoomend', updateZoomLevel);
updateZoomLevel();

map.on("load", () => {
    // Add top-left custom controls (Home, Geolocate, Search)
    map.addControl(homeControl, "top-left");
    // Add GeolocationControl to the map
    map.addControl(geolocationControl, "top-left");
    // Add the Navigation Control for zooming on the top-right
    map.addControl(navigateControl, "top-right");
    map.addControl(geocoderControl, "top-right");

    home(config.usBounds);
});

// Handle map errors
map.on("error", (e) => {
    console.error("Map error: ", e.error);
});
