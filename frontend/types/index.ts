/** Where to reach an external device, when the operator gives the address directly. */
export type ExternalConnection = {
  host: string;
  port?: number;
  username?: string;
  password?: string;
  netmiko_device_type?: string;
  command?: string;
};

export type CreateDeviceInput = {
  device_id: string;
  device_name: string;
  vendor: string;
  standard_device: string;
  /** External devices only: skips the built-in lab addresses and connects here. */
  connection?: ExternalConnection;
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
  is_connected?: boolean;
  is_external?: boolean;
  lab_key?: string | null;
};

/** One required-configuration setting where a live connection and a new device disagree. */
export type ConflictingSetting = {
  setting: string;
  connected_value: unknown;
  requested_value: unknown;
};

/** Result of checking a standard device against the devices already connected. */
export type ConnectionCheck = {
  conflict: boolean;
  device_id: string;
  message?: string | null;
  conflicting_settings: ConflictingSetting[];
  connected_device_id?: string | null;
  connected_device_label?: string | null;
  recommended_device_id?: string | null;
  recommended_device_label?: string | null;
  disconnect_notice?: string | null;
};
