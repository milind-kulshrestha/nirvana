// Shown only after this long with no stream event, so it never flickers
// between tokens.
const IDLE_MS = 1000;

// Seconds since the last stream event, or null while events are still flowing.
export function idleSeconds(now, lastEventAt) {
  if (!lastEventAt || now - lastEventAt < IDLE_MS) return null;
  return Math.floor((now - lastEventAt) / 1000);
}
