// Poll/diff watermark logic for alert notifications (#80).
//
// Delivery is polling `GET /api/alerts` on an interval. An alert has "newly
// fired" when its `last_triggered_at` advances past what we saw last poll.
// We key off the timestamp, NOT `status`, because repeat alerts stay
// `status === "armed"` after firing (backend evaluation.py:110) and would
// otherwise be missed.

/**
 * Diff the latest alerts against the previous watermark map.
 *
 * @param {Object<string, string|null>|null} prev - map of alert id ->
 *   last-seen `last_triggered_at` (null when never triggered). Pass `null`
 *   for the very first poll to seed without firing (avoids boot spam).
 * @param {Array<{id:number,last_triggered_at:string|null}>} alerts
 * @returns {{ fired: Array, watermarks: Object<string, string|null> }}
 */
export function diffFiredAlerts(prev, alerts) {
  const watermarks = {};
  const fired = [];
  const seeding = prev === null || prev === undefined;

  for (const alert of alerts) {
    const ts = alert.last_triggered_at ?? null;
    watermarks[alert.id] = ts;

    if (seeding) continue;
    if (ts === null) continue;
    if (ts !== (prev[alert.id] ?? null)) {
      fired.push(alert);
    }
  }

  return { fired, watermarks };
}

/**
 * Run one poll cycle: fetch the alerts, diff against the previous watermarks,
 * notify each newly-fired alert, and return the advanced watermarks. A failed
 * fetch is swallowed — the previous watermarks are returned unchanged so a
 * flaky poll can't spuriously re-fire or lose state.
 *
 * @param {{
 *   fetchAlerts: () => Promise<Array>,
 *   prevWatermarks: Object<string,string|null>|null,
 *   notify: (alert) => (void|Promise<void>),
 * }} deps
 * @returns {Promise<Object<string,string|null>|null>} the next watermarks
 */
export async function runAlertPoll({ fetchAlerts, prevWatermarks, notify }) {
  let alerts;
  try {
    alerts = await fetchAlerts();
  } catch {
    return prevWatermarks;
  }

  const { fired, watermarks } = diffFiredAlerts(prevWatermarks, alerts);
  for (const alert of fired) {
    await notify(alert);
  }
  return watermarks;
}
