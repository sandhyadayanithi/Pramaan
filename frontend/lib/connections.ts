/**
 * Which standard devices the admin is currently connected to, for the length of the
 * browser session. Selecting a standard device establishes its connection; the backend
 * connection-check uses this list to spot a device whose configuration cannot be applied
 * while another one is live. External devices are not tracked here.
 */

const CONNECTED_KEY = 'pramaanConnectedDevices';
const DISCONNECT_NOTICE_KEY = 'pramaanDisconnectNotice';

type DisconnectNotice = { deviceId: string; message: string };

function readSession<T>(key: string, fallback: T): T {
  if (typeof window === 'undefined') return fallback;
  try {
    const raw = sessionStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function getConnectedDeviceIds(): string[] {
  const stored = readSession<string[]>(CONNECTED_KEY, []);
  return Array.isArray(stored) ? stored : [];
}

export function rememberConnectedDevice(deviceId: string): void {
  if (typeof window === 'undefined') return;
  const ids = getConnectedDeviceIds();
  if (!ids.includes(deviceId)) ids.push(deviceId);
  sessionStorage.setItem(CONNECTED_KEY, JSON.stringify(ids));
}

export function forgetConnectedDevice(deviceId: string): void {
  if (typeof window === 'undefined') return;
  const remaining = getConnectedDeviceIds().filter((id) => id !== deviceId);
  sessionStorage.setItem(CONNECTED_KEY, JSON.stringify(remaining));
}

/**
 * Queue the message shown once the audit of ``deviceId`` finishes its apply/reject pass -
 * the connection that had to be dropped to keep auditing this device.
 */
export function setPendingDisconnectNotice(deviceId: string, message: string): void {
  if (typeof window === 'undefined') return;
  const notice: DisconnectNotice = { deviceId, message };
  sessionStorage.setItem(DISCONNECT_NOTICE_KEY, JSON.stringify(notice));
}

/** Read and clear the queued notice, if it belongs to this device. */
export function takePendingDisconnectNotice(deviceId: string): string | null {
  if (typeof window === 'undefined') return null;
  const notice = readSession<DisconnectNotice | null>(DISCONNECT_NOTICE_KEY, null);
  if (!notice || notice.deviceId !== deviceId) return null;
  sessionStorage.removeItem(DISCONNECT_NOTICE_KEY);
  return notice.message;
}
