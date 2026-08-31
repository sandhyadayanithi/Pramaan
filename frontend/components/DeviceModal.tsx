import { FormEvent, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, X } from 'lucide-react';
import { createDevice } from '@/lib/api';

type SelectedDevice = { name: string; vendor: string };

type DeviceModalProps = {
  open: boolean;
  mode: 'standard' | 'external';
  standardDevice: SelectedDevice | null;
  onClose: () => void;
  onSuccess: (deviceId: string) => void;
};

type FormValues = { deviceId: string; deviceName: string; vendor: string };

export function DeviceModal({ open, mode, standardDevice, onClose, onSuccess }: DeviceModalProps) {
  const [values, setValues] = useState<FormValues>({ deviceId: '', deviceName: '', vendor: '' });
  const [errors, setErrors] = useState<Partial<FormValues>>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setValues({ deviceId: '', deviceName: '', vendor: standardDevice?.vendor ?? '' });
      setErrors({});
    }
  }, [open, standardDevice]);

  if (!open) return null;

  const updateValue = (key: keyof FormValues, value: string) => {
    setValues((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const nextErrors: Partial<FormValues> = {};
    if (!values.deviceId.trim()) nextErrors.deviceId = 'Device ID is required.';
    if (!values.deviceName.trim()) nextErrors.deviceName = 'Device name is required.';
    if (!values.vendor.trim()) nextErrors.vendor = 'Vendor is required.';
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      return;
    }

    setIsSubmitting(true);
    createDevice({
        device_id: values.deviceId.trim(),
        device_name: values.deviceName.trim(),
        vendor: values.vendor.trim(),
        standard_device: standardDevice?.name ?? 'External device',
      })
      .then((response) => {
        onSuccess(response.device_id);
        onClose();
      })
      .catch(() => {
        setErrors({ deviceId: 'We could not register this device. Please try again.' });
      })
      .finally(() => setIsSubmitting(false));
  };

  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-[hsl(var(--primary)/.47)] p-4 backdrop-blur-[5px]" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-labelledby="device-modal-title" className="w-full max-w-[510px] overflow-hidden rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] shadow-[0_30px_90px_hsl(184_44%_14%/.28)]">
        <div className="flex items-start justify-between border-b border-[hsl(var(--border))] px-6 py-5 sm:px-8">
          <div>
            <div className="eyebrow mb-2 text-[hsl(var(--muted-foreground))]">device registry / intake</div>
            <h2 id="device-modal-title" className="font-display text-2xl font-bold tracking-[-.04em] text-[hsl(var(--primary))]">{mode === 'external' ? 'Configure external device' : 'Add a device'}</h2>
            <p className="mt-1.5 text-[13px] text-[hsl(var(--muted-foreground))]">{mode === 'external' ? 'Add the details for the network device you want to connect.' : 'Register the endpoint that Pramaan should understand first.'}</p>
          </div>
          <button type="button" onClick={onClose} className="grid size-8 place-items-center rounded-full text-[hsl(var(--muted-foreground))] transition-colors hover:bg-[hsl(var(--muted))] hover:text-[hsl(var(--primary))]" aria-label="Close dialog" data-testid="button-close-device-modal"><X size={17} /></button>
        </div>
        <form onSubmit={submit} className="space-y-5 px-6 py-6 sm:px-8">
          <Field label="Device ID" hint="A unique identifier in your inventory" value={values.deviceId} error={errors.deviceId} onChange={(value) => updateValue('deviceId', value)} testId="input-device-id" placeholder="e.g. edge-sfo-042" />
          <Field label="Device Name" hint="A recognizable name for your team" value={values.deviceName} error={errors.deviceName} onChange={(value) => updateValue('deviceName', value)} testId="input-device-name" placeholder="e.g. SFO edge router" />
          <Field label="Vendor" hint="The manufacturer of this device" value={values.vendor} error={errors.vendor} onChange={(value) => updateValue('vendor', value)} testId="input-device-vendor" placeholder="e.g. Cisco" />
          {errors.deviceId?.includes('could not') && <div className="flex items-start gap-2 rounded-[10px] border border-[hsl(var(--destructive)/.24)] bg-[hsl(var(--destructive)/.07)] px-3 py-2.5 text-[12px] text-[hsl(var(--destructive))]" data-testid="status-device-error"><AlertCircle size={15} className="mt-0.5 shrink-0" /> We could not register this device. Please check the details and try again.</div>}
          <div className="flex flex-col-reverse gap-3 border-t border-[hsl(var(--border))] pt-5 sm:flex-row sm:justify-end">
            <button type="button" onClick={onClose} className="rounded-full px-5 py-3 text-[13px] font-bold text-[hsl(var(--muted-foreground))] transition-colors hover:bg-[hsl(var(--muted))] hover:text-[hsl(var(--primary))]" data-testid="button-cancel-device">Cancel</button>
            <button type="submit" disabled={isSubmitting} className="inline-flex items-center justify-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 py-3 text-[13px] font-bold text-[hsl(var(--primary-foreground))] transition-all hover:bg-[hsl(184_44%_20%)] disabled:cursor-not-allowed disabled:opacity-55" data-testid="button-add-device">
              {isSubmitting ? <><Loader2 size={15} className="animate-spin" /> Adding device</> : <><CheckCircle2 size={15} /> Add Device</>}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function Field({ label, hint, value, error, onChange, testId, placeholder }: { label: string; hint: string; value: string; error?: string; onChange: (value: string) => void; testId: string; placeholder: string }) {
  return (
    <label className="block">
      <span className="flex items-baseline justify-between gap-3 text-[13px] font-bold text-[hsl(var(--primary))]"><span>{label}</span><span className="font-mono text-[9px] font-normal uppercase tracking-wider text-[hsl(var(--muted-foreground))]">{hint}</span></span>
      <input value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} className={`mt-2 h-11 w-full rounded-[9px] border bg-[hsl(var(--background))] px-3.5 text-[13px] text-[hsl(var(--primary))] transition-colors placeholder:text-[hsl(var(--muted-foreground)/.6)] ${error ? 'border-[hsl(var(--destructive))]' : 'border-[hsl(var(--input))] focus:border-[hsl(var(--primary))]'}`} data-testid={testId} />
      {error && <span className="mt-1.5 block text-[11px] text-[hsl(var(--destructive))]" data-testid={`error-${testId.replace('input-', '')}`}>{error}</span>}
    </label>
  );
}