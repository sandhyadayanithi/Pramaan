import { ArrowRight, ChevronDown } from 'lucide-react';

export type DeviceOption = {
  name: string;
  vendor: string;
  code: string;
};

export const DEVICE_OPTIONS: DeviceOption[] = [
  { name: 'Cisco IOS Router', vendor: 'Cisco', code: 'CSR' },
  { name: 'FortiGate Firewall', vendor: 'Fortinet', code: 'FGT' },
  { name: 'Juniper Junos Router', vendor: 'Juniper', code: 'JNR' },
];

type DeviceSelectorProps = {
  selected: DeviceOption | null;
  onSelect: (device: DeviceOption | null) => void;
  onChoose: () => void;
};

export function DeviceSelector({ selected, onSelect, onChoose }: DeviceSelectorProps) {
  return (
    <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
      <label className="block">
        <span className="mb-2 block font-mono text-[10px] uppercase tracking-[.14em] text-[hsl(var(--muted-foreground))]">
          Standard device
        </span>
        <span className="relative block">
          <select
            value={selected?.name ?? ''}
            onChange={(event) => {
              const next = DEVICE_OPTIONS.find((device) => device.name === event.target.value) ?? null;
              onSelect(next);
            }}
            className="h-12 w-full appearance-none rounded-[10px] border border-[hsl(var(--input))] bg-[hsl(var(--background))] px-4 pr-11 text-[13px] font-semibold text-[hsl(var(--primary))] outline-none transition-colors focus:border-[hsl(var(--primary))]"
            data-testid="select-standard-device"
          >
            <option value="">Choose a device type</option>
            {DEVICE_OPTIONS.map((device) => (
              <option value={device.name} key={device.name}>
                {device.name}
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
        disabled={!selected}
        onClick={onChoose}
        className="group inline-flex h-12 items-center justify-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 text-[12px] font-bold text-[hsl(var(--primary-foreground))] transition-all hover:-translate-y-0.5 hover:bg-[hsl(184_44%_20%)] disabled:cursor-not-allowed disabled:bg-[hsl(var(--muted))] disabled:text-[hsl(var(--muted-foreground))] disabled:shadow-none"
        data-testid="button-choose-device"
      >
        Choose Device
        <ArrowRight size={14} className="transition-transform group-hover:translate-x-1" />
      </button>
    </div>
  );
}