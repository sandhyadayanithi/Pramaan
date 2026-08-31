export type CreateDeviceInput = {
  device_id: string;
  device_name: string;
  vendor: string;
  standard_device: string;
};

export type DeviceCreated = {
  success: boolean;
  message: string;
  device_id: string;
};