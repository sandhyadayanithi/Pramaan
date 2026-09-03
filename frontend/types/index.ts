export type CreateDeviceInput = {
  device_id: string;
  device_name: string;
  vendor: string;
  standard_device: string;
};

/** One simulated lab device probed while scanning for hardware near the app. */
export type DiscoveredLabDevice = {
  lab_key: string;
  vendor: string;
  model: string;
  device_type: string;
  host: string;
  port: number;
  netmiko_device_type: string;
  reachable: boolean;
  detected_hostname?: string | null;
  identity?: string | null;
  error?: string | null;
};

export type DeviceCreated = {
  success: boolean;
  message: string;
  device_id: string;
  is_external?: boolean;
  discovered_devices?: DiscoveredLabDevice[];
  bound_lab_key?: string | null;
};

export type DiscoveryResponse = {
  success: boolean;
  device_id: string;
  message: string;
  discovered_devices: DiscoveredLabDevice[];
  bound_lab_key?: string | null;
};

export type DeviceDetail = {
  device_id: string;
  hostname: string;
  vendor: string;
  model: string;
  device_type: string;
  required_configuration: Record<string, unknown>;
  is_external?: boolean;
  lab_key?: string | null;
};
