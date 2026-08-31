import type { CreateDeviceInput, DeviceCreated } from '@/types';

export async function createDevice(input: CreateDeviceInput): Promise<DeviceCreated> {
  const response = await fetch('/api/devices', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });

  if (!response.ok) {
    throw new Error('Unable to configure device');
  }

  return response.json() as Promise<DeviceCreated>;
}