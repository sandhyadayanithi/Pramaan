import { ArrowRight, ChevronDown } from 'lucide-react';

export type DeviceOption = {
  device_id: string;
  hostname: string;
  vendor: string;
  model: string;
  device_type: string;
  required_configuration?: any;
  is_connected?: boolean;
};

type DeviceSelectorProps = {
  devices: DeviceOption[];
  selected: DeviceOption | null;
  onSelect: (device: DeviceOption | null) => void;
  onChoose: () => void;
  isLoading?: boolean;
  showAlreadyConnected?: boolean;
};

export function getDeviceOptionLabel(device: DeviceOption): string {
  const vendor = device.vendor?.trim() || '';
  const model = device.model?.trim() || '';
  const hostname = device.hostname?.trim() || '';
  const deviceId = device.device_id?.trim() || '';
  const deviceType = device.device_type?.trim() || '';

  // Determine primary model name
  let primaryName = model;
  if (!primaryName || primaryName.toLowerCase().endsWith('device')) {
    primaryName = (hostname && hostname.toLowerCase() !== `${vendor} device`.toLowerCase())
      ? hostname
      : `${deviceType}`.trim();
  }

  let vendorAndModel = primaryName.toLowerCase().startsWith(vendor.toLowerCase())
    ? primaryName
    : `${vendor} ${primaryName}`.trim();

  if (!vendorAndModel) {
    vendorAndModel = deviceId;
  }

  // Determine bracket tag: use hostname if distinct from vendorAndModel and model, else fallback to deviceId
  let bracketTag = hostname;
  if (
    !bracketTag ||
    bracketTag.toLowerCase() === vendorAndModel.toLowerCase() ||
    bracketTag.toLowerCase() === model.toLowerCase()
  ) {
    bracketTag = deviceId;
  }

  return `${vendorAndModel} (${bracketTag})`;
}

export function DeviceSelector({ devices, selected, onSelect, onChoose, isLoading, showAlreadyConnected }: DeviceSelectorProps) {
  return (
    <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
      <label className="block">
        <span className="mb-2 block font-mono text-[10px] uppercase tracking-[.14em] text-[hsl(var(--muted-foreground))]">
          Standard device
        </span>
        <span className="relative block">
          <select
            value={selected?.device_id ?? ''}
            onChange={(event) => {
              const next = devices.find((device) => device.device_id === event.target.value) ?? null;
              onSelect(next);
            }}
            disabled={isLoading}
            className="h-12 w-full appearance-none rounded-[10px] border border-[hsl(var(--input))] bg-[hsl(var(--background))] px-4 pr-11 text-[13px] font-semibold text-[hsl(var(--primary))] outline-none transition-colors focus:border-[hsl(var(--primary))] disabled:opacity-50"
            data-testid="select-standard-device"
          >
            <option value="">{isLoading ? 'Loading devices...' : 'Choose a device type'}</option>
            {devices.map((device) => (
              <option value={device.device_id} key={device.device_id}>
                {getDeviceOptionLabel(device)}
              </option>
            ))}
          </select>
          <ChevronDown
            aria-hidden="true"
            size={16}
            className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-[hsl(var(--muted-foreground))]"
          />
        </span>
      </label>
      <button
        type="button"
        disabled={!selected || isLoading}
        onClick={onChoose}
        className="group inline-flex h-12 items-center justify-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 text-[12px] font-bold text-[hsl(var(--primary-foreground))] transition-all hover:-translate-y-0.5 hover:bg-[hsl(184_44%_20%)] disabled:cursor-not-allowed disabled:bg-[hsl(var(--muted))] disabled:text-[hsl(var(--muted-foreground))] disabled:shadow-none"
        data-testid="button-choose-device"
      >
        {isLoading ? 'Loading...' : showAlreadyConnected ? 'Run Checks Anyway' : 'Choose Device'}
        <ArrowRight size={14} className="transition-transform group-hover:translate-x-1" />
      </button>
    </div>
  );
}