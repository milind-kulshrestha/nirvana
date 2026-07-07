// Shared route target for the desktop notification click handler (#98).
//
// Tauri's plugin-notification exposes one global onAction — it can't tell
// which notification was clicked. Each sender records its route when it fires;
// the single onAction listener (registered in useAlertNotifications) navigates
// to whoever fired last. Racy if two fire in the same instant — acceptable for
// one morning briefing a day alongside price alerts.

let lastRoute = '/alerts';

export function setLastNotificationRoute(route) {
  lastRoute = route;
}

export function getLastNotificationRoute() {
  return lastRoute;
}
