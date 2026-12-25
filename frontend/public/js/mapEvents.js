// @ts-check

/** Events that the controls send through the map. */
export const mapEvents = Object.freeze({
  home: "home",
  locating: "geolocationStart",
  located: "geolocationSuccess",
  locationFailed: "geolocationError",
});

/**
 * @typedef {object} Coordinates
 * @property {number} latitude
 * @property {number} longitude
 */

/** @typedef {{ coords: Coordinates }} LocatedEvent */
/** @typedef {{ message: string }} LocationFailedEvent */
