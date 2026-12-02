import { config } from "./mapConfig.js";

export async function requestNominatim(endpoint, parameters) {
  const url = new URL(endpoint, config.nominatimServer.url);
  url.search = new URLSearchParams(parameters).toString();

  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Nominatim ${endpoint} returned HTTP ${response.status}`);
  }
  return response.json();
}
