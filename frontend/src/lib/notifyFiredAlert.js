// Deliver one fired alert (#80): native OS notification first, in-app toast as
// the graceful fallback when the OS permission is denied or the native API is
// unavailable (web mode). Delivery primitives are injected so this stays unit
// testable and free of Tauri/sonner imports.

/**
 * @param {{id:number,message:string}} alert
 * @param {{ sendNative: (alert) => Promise<boolean>, showToast: (alert) => void }} deps
 * @returns {Promise<'native'|'toast'>} which channel delivered the alert
 */
export async function notifyFiredAlert(alert, { sendNative, showToast }) {
  try {
    if (await sendNative(alert)) return 'native';
  } catch {
    // Native path unavailable (web mode) or errored — fall through to toast.
  }
  showToast(alert);
  return 'toast';
}
