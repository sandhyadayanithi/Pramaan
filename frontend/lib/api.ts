import type {
  ConnectionCheck,
  CreateDeviceInput,
  DeviceCreated,
  DeviceDetail,
  DiscoveryResponse,
} from '@/types';

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? 'http://127.0.0.1:8000';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    cache: 'no-store',
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-cache, no-store, must-revalidate',
      'Pragma': 'no-cache',
      ...init?.headers,
    },
    ...init,
  });

  if (!response.ok) {
    let detail = `Request to ${path} failed (${response.status}).`;
    try {
      const body = await response.json();
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
    } catch {
      // Non-JSON error body - keep the generic message.
    }
    throw new Error(detail);
  }

  return response.json() as Promise<T>;
}

export function createDevice(input: CreateDeviceInput): Promise<DeviceCreated> {
  return request<DeviceCreated>('/api/devices', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

/** Re-scan for the simulated lab device matching a registered external device. */
export function discoverNearbyDevices(deviceId: string): Promise<DiscoveryResponse> {
  return request<DiscoveryResponse>(`/api/devices/${encodeURIComponent(deviceId)}/discover`, {
    method: 'POST',
  });
}

/** Lock an external device onto one of the devices that answered the scan. */
export function bindLabDevice(deviceId: string, labKey: string): Promise<DeviceDetail> {
  return request<DeviceDetail>(`/api/devices/${encodeURIComponent(deviceId)}/bind`, {
    method: 'POST',
    body: JSON.stringify({ lab_key: labKey }),
  });
}

export function getDevice(deviceId: string): Promise<DeviceDetail> {
  return request<DeviceDetail>(`/api/devices/${encodeURIComponent(deviceId)}`, { cache: 'no-store' });
}

export function listDevices(): Promise<DeviceDetail[]> {
  return request<DeviceDetail[]>('/api/devices', { cache: 'no-store' });
}

export function disconnectDevice(deviceId: string): Promise<{ success: boolean; device_id: string; is_connected: boolean }> {
  return request<{ success: boolean; device_id: string; is_connected: boolean }>(
    `/api/devices/${encodeURIComponent(deviceId)}/disconnect`,
    { method: 'POST' }
  );
}

export function checkDeviceExists(deviceId: string): Promise<{ exists: boolean }> {
  return request<{ exists: boolean }>(`/api/devices/${encodeURIComponent(deviceId)}/exists`);
}

/**
 * Ask the backend whether connecting to a standard device clashes with a device the
 * admin is already connected to.
 */
export function checkDeviceConnection(
  deviceId: string,
  connectedDeviceIds: string[],
): Promise<ConnectionCheck> {
  return request<ConnectionCheck>(`/api/devices/${encodeURIComponent(deviceId)}/connection-check`, {
    method: 'POST',
    body: JSON.stringify({ connected_device_ids: connectedDeviceIds }),
  });
}

/**
 * Render a required/actual policy value for display.
 * Values come from devices.required_configuration, so they are booleans, numbers,
 * strings, or comparison objects like { type: 'min', value: 12 }.
 */
export function formatPolicyValue(value: unknown): string | null {
  if (value === undefined || value === null) return null;
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'object') {
    const obj = value as Record<string, unknown>;
    if ('type' in obj && 'value' in obj) return `${obj.type} ${String(obj.value)}`;
    return JSON.stringify(obj);
  }
  return String(value);
}
