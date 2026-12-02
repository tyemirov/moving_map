import {mapConfig, config} from "./mapConfig.js";
import {homeControl} from "./homeControl.js";
import {geolocationControl} from "./geolocationControl.js";
import {geocoderControl} from "./geocoderControl.js";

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

geolocationControl.on("geolocationSuccess", (position) => {
    // Get user location directly from the event
    const userLocation = [position.coords.longitude, position.coords.latitude];
    console.log("User coordinates: ", userLocation);

    // First request: Get the address
    const addressRequest = `${config.nominatimServer.url}reverse?format=geojson&lat=${userLocation[1]}&lon=${userLocation[0]}&polygon_geojson=0`;
    console.log("Address request: ", addressRequest);

    // Make the first call to Nominatim's reverse geocoding API to get the address
    fetch(addressRequest)
        .then(response => response.json())
        .then(data => {
            const address = data.features[0].properties.address;

            if (address && address.county) {
                console.log("County name from address:", address.county);

                // Second request: Get the county boundary based on the county name
                const boundaryRequest = `${config.nominatimServer.url}search?format=geojson&county=${encodeURIComponent(address.county)}&state=${encodeURIComponent(address.state)}&polygon_geojson=1&limit=1`;
                console.log("Boundary request: ", boundaryRequest);

                // Make the second call to Nominatim's API to get the boundary
                fetch(boundaryRequest)
                    .then(response => response.json())
                    .then(boundaryData => {
                        const countyFeature = boundaryData.features[0]; // Get the first feature (if any)

                        if (countyFeature) {
                            const countyGeoJson = countyFeature.geometry; // Get GeoJSON geometry of the county

                            // Get the bounding box of the county
                            const countyBbox = turf.bbox(countyGeoJson);

                            // Zoom to the county by fitting the bounding box
                            map.fitBounds(countyBbox, {
                                padding: 20,
                                maxZoom: 12, // Limit zoom level
                                duration: 1000, // Set zoom duration
                            });

                            console.log("County boundary added to the map.");
                        } else {
                            console.log("No boundary found for county:", address.county);
                        }
                    })
                    .catch(error => {
                        console.error("Error with boundary request:", error);
                    });
            } else {
                console.log("No county found for this location.");
            }
        })
        .catch(error => {
            console.error("Error with address request:", error);
        });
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
