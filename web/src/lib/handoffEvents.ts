/** Notifies listeners that handoff state changed outside the inbox poll. */
const EVENT_NAME = "asic-flow:handoffs-changed";

export function notifyHandoffsChanged(): void {
  window.dispatchEvent(new Event(EVENT_NAME));
}

export function onHandoffsChanged(listener: () => void): () => void {
  window.addEventListener(EVENT_NAME, listener);

  return () => window.removeEventListener(EVENT_NAME, listener);
}
