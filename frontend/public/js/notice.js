// @ts-check

/** @typedef {"location" | "map"} NoticeTopic */

/** @type {Map<NoticeTopic, string>} */
const messages = new Map();

function render() {
  const notice = /** @type {HTMLElement} */ (document.getElementById("notice"));
  const text = [...messages.values()].join(" ");
  // A screen reader announces each change, also one to the same text.
  if (notice.textContent === text) return;
  notice.textContent = text;
  notice.hidden = messages.size === 0;
}

/**
 * Show one failure until another message for the topic replaces it or the failure ends.
 * @param {NoticeTopic} topic
 * @param {string} message
 */
export function showNotice(topic, message) {
  messages.set(topic, message);
  render();
}

/** @param {NoticeTopic} topic */
export function clearNotice(topic) {
  messages.delete(topic);
  render();
}
