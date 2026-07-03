// Native OS notification sender (#80). Desktop-only: guarded by isTauri() and
// the Tauri plugin is dynamically imported so web-mode bundles never load it.
// Returns true when a native notification was shown, false when it can't be
// (web mode, or the OS permission is unavailable/denied) so the caller can fall
// back to an in-app toast.
import { isTauri } from './isTauri';

const NOTIFICATION_TITLE = 'Nirvana Alert';

/**
 * @param {{message:string}} alert
 * @returns {Promise<boolean>} whether a native notification was shown
 */
export async function sendNativeNotification(alert) {
  if (!isTauri()) return false;

  const { isPermissionGranted, requestPermission, sendNotification } = await import(
    '@tauri-apps/plugin-notification'
  );

  let granted = await isPermissionGranted();
  if (!granted) {
    granted = (await requestPermission()) === 'granted';
  }
  if (!granted) return false;

  sendNotification({ title: NOTIFICATION_TITLE, body: alert.message });
  return true;
}
