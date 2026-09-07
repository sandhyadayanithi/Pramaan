import { FormEvent, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Network,
  RadioTower,
  RefreshCw,
  Router,
  X,
} from 'lucide-react';
import { bindLabDevice, checkDeviceExists, createDevice, discoverNearbyDevices, getDevice } from '@/lib/api';
import type { DiscoveredLabDevice } from '@/types';

type SelectedDevice = { name: string; vendor: string };

type DeviceModalProps = {
  open: boolean;
  mode: 'standard' | 'external';
  standardDevice: SelectedDevice | null;
  onClose: () => void;
  onSuccess: (deviceId: string) => void;
};

type FormValues = {
  deviceId: string;
  deviceName: string;
  vendor: string;
  host: string;
  port: string;
  username: string;
  password: string;
};

/** 'form' collects the device details, 'exists_prompt' handles existing devices, 'discovery' shows what was found nearby. */
type Stage = 'form' | 'exists_prompt' | 'discovery';

const EXTERNAL_MARKER = 'External device';

const EMPTY_FORM: FormValues = {
  deviceId: '',
  deviceName: '',
  vendor: '',
  host: '',
  port: '22',
  username: '',
  password: '',
};

export function DeviceModal({ open, mode, standardDevice, onClose, onSuccess }: DeviceModalProps) {
  const router = useRouter();
  const [values, setValues] = useState<FormValues>({ ...EMPTY_FORM });
  const [errors, setErrors] = useState<Partial<FormValues>>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [stage, setStage] = useState<Stage>('form');
  const [discovered, setDiscovered] = useState<DiscoveredLabDevice[]>([]);
  const [discoveryMessage, setDiscoveryMessage] = useState('');
  const [selectedLabKey, setSelectedLabKey] = useState<string | null>(null);
  const [isScanning, setIsScanning] = useState(false);
  const [isContinuing, setIsContinuing] = useState(false);
  const [stageError, setStageError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setValues({ ...EMPTY_FORM, vendor: standardDevice?.vendor ?? '' });
      setErrors({});
      setStage('form');
      setDiscovered([]);
      setDiscoveryMessage('');
      setSelectedLabKey(null);
      setStageError(null);
    }
  }, [open, standardDevice]);

  if (!open) return null;

  const isExternal = mode === 'external';
  const reachable = discovered.filter((device) => device.reachable);

  const updateValue = (key: keyof FormValues, value: string) => {
    setValues((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  };

  const submit = async (event: FormEvent<HTMLFormElement> | null, skipCheck = false) => {
    if (event) event.preventDefault();
    const nextErrors: Partial<FormValues> = {};
    if (!values.deviceId.trim()) nextErrors.deviceId = 'Device ID is required.';
    if (!values.deviceName.trim()) nextErrors.deviceName = 'Device name is required.';
    if (!values.vendor.trim()) nextErrors.vendor = 'Vendor is required.';
    if (isExternal) {
      if (!values.host.trim()) nextErrors.host = 'Host or IP address is required.';
      if (!values.username.trim()) nextErrors.username = 'SSH username is required.';
      const port = Number(values.port);
      if (!Number.isInteger(port) || port < 1 || port > 65535) nextErrors.port = 'Enter a port between 1 and 65535.';
    }
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      return;
    }

    setIsSubmitting(true);
    setStageError(null);

    try {
      if (isExternal && !skipCheck) {
        // Step 1: Check if this Netmiko device already exists in the DB
        const { exists } = await checkDeviceExists(values.deviceId.trim());
        if (exists) {
          setStage('exists_prompt');
          setIsSubmitting(false);
          return;
        }
      }

      // Step 2: Register device
      const response = await createDevice({
        device_id: values.deviceId.trim(),
        device_name: values.deviceName.trim(),
        vendor: values.vendor.trim(),
        standard_device: standardDevice?.name ?? EXTERNAL_MARKER,
        ...(isExternal
          ? {
              connection: {
                host: values.host.trim(),
                port: Number(values.port) || 22,
                username: values.username.trim(),
                password: values.password,
              },
            }
          : {}),
      });

      onSuccess(response.device_id);

      if (!isExternal) {
        onClose();
        return;
      }

      // External devices continue into discovery
      setDiscovered(response.discovered_devices ?? []);
      setDiscoveryMessage(response.message);
      setSelectedLabKey(response.bound_lab_key ?? null);
      setStage('discovery');
    } catch (error) {
      const message = error instanceof Error ? error.message : 'We could not register this device.';
      if (isExternal && stage === 'discovery') setStageError(message);
      else setErrors({ deviceId: message });
    } finally {
      setIsSubmitting(false);
    }
  };

  const useExistingConfiguration = async () => {
    setIsSubmitting(true);
    try {
      const deviceId = values.deviceId.trim();
      const fullDevice = await getDevice(deviceId);
      // Treat as standard device by skipping Netmiko flow
      sessionStorage.setItem('selectedDevice', JSON.stringify(fullDevice));
      onSuccess(deviceId);
      onClose();
      router.push('/chat');
    } catch (error) {
      setErrors({ deviceId: error instanceof Error ? error.message : 'Failed to load existing device.' });
      setStage('form');
    } finally {
      setIsSubmitting(false);
    }
  };

  const rescan = async () => {
    setIsScanning(true);
    setStageError(null);
    try {
      const response = await discoverNearbyDevices(values.deviceId.trim());
      setDiscovered(response.discovered_devices);
      setDiscoveryMessage(response.message);
      setSelectedLabKey(response.bound_lab_key ?? null);
    } catch (error) {
      setStageError(error instanceof Error ? error.message : 'Scan failed.');
    } finally {
      setIsScanning(false);
    }
  };

  const continueToAudit = async () => {
    if (!selectedLabKey) return;
    setIsContinuing(true);
    setStageError(null);
    try {
      const deviceId = values.deviceId.trim();
      await bindLabDevice(deviceId, selectedLabKey);
      const fullDevice = await getDevice(deviceId);
      sessionStorage.setItem('selectedDevice', JSON.stringify(fullDevice));
      onClose();
      router.push('/chat');
    } catch (error) {
      setStageError(error instanceof Error ? error.message : 'Could not open the audit workflow.');
    } finally {
      setIsContinuing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-[hsl(var(--primary)/.47)] p-4 backdrop-blur-[5px]" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-labelledby="device-modal-title" className="flex w-full max-w-[510px] flex-col rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] shadow-[0_30px_90px_hsl(184_44%_14%/.28)]" style={{ maxHeight: '95dvh' }}>
        <div className="flex shrink-0 items-start justify-between border-b border-[hsl(var(--border))] px-6 py-5 sm:px-8">
          <div>
            <div className="eyebrow mb-2 text-[hsl(var(--muted-foreground))]">{stage === 'discovery' ? 'device registry / discovery' : 'device registry / intake'}</div>
            <h2 id="device-modal-title" className="font-display text-2xl font-bold tracking-[-.04em] text-[hsl(var(--primary))]">{stage === 'discovery' ? 'Nearby devices' : isExternal ? 'Configure external device' : 'Add a device'}</h2>
            <p className="mt-1.5 text-[13px] text-[hsl(var(--muted-foreground))]">{stage === 'discovery' ? 'Pramaan scanned for the network device matching these details.' : isExternal ? 'Add the details for the network device you want to connect.' : 'Register the endpoint that Pramaan should understand first.'}</p>
          </div>
          <button type="button" onClick={onClose} className="grid size-8 shrink-0 place-items-center rounded-full text-[hsl(var(--muted-foreground))] transition-colors hover:bg-[hsl(var(--muted))] hover:text-[hsl(var(--primary))]" aria-label="Close dialog" data-testid="button-close-device-modal"><X size={17} /></button>
        </div>

        <div className="min-h-0 overflow-y-auto">

        {stage === 'form' ? (
          <form onSubmit={(e) => submit(e)} className="space-y-5 px-6 py-6 sm:px-8">
            <Field label="Device ID" hint="A unique identifier in your inventory" value={values.deviceId} error={errors.deviceId} onChange={(value) => updateValue('deviceId', value)} testId="input-device-id" placeholder="e.g. edge-sfo-042" />
            <Field label="Device Name" hint="A recognizable name for your team" value={values.deviceName} error={errors.deviceName} onChange={(value) => updateValue('deviceName', value)} testId="input-device-name" placeholder="e.g. SFO edge router" />
            <Field label="Vendor" hint="The manufacturer of this device" value={values.vendor} error={errors.vendor} onChange={(value) => updateValue('vendor', value)} testId="input-device-vendor" placeholder="e.g. Cisco" />
            {isExternal && (
              <div className="space-y-4 rounded-[12px] border border-[hsl(var(--border))] bg-[hsl(var(--accent)/.07)] p-4">
                <div className="flex items-center gap-2">
                  <Network size={14} className="text-[hsl(var(--primary))]" />
                  <span className="text-[12px] font-bold text-[hsl(var(--primary))]">Direct SSH connection</span>
                </div>
                <div className="grid gap-4 sm:grid-cols-[1.6fr_.7fr]">
                  <Field label="Host / IP" hint="Where the device is running" value={values.host} error={errors.host} onChange={(value) => updateValue('host', value)} testId="input-device-host" placeholder="e.g. 192.168.0.201" />
                  <Field label="Port" hint="SSH port" value={values.port} error={errors.port} onChange={(value) => updateValue('port', value)} testId="input-device-port" placeholder="22" />
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Username" hint="SSH login" value={values.username} error={errors.username} onChange={(value) => updateValue('username', value)} testId="input-device-username" placeholder="e.g. admin" />
                  <Field label="Password" hint="SSH password" value={values.password} error={errors.password} onChange={(value) => updateValue('password', value)} testId="input-device-password" placeholder="••••••••" type="password" />
                </div>
                <p className="text-[11px] leading-4 text-[hsl(var(--muted-foreground))]">
                  Pramaan connects to this address over SSH and reads the live running configuration - no database involved.
                  If the device sits on another machine, use its LAN address, or forward the port to this machine
                  (<span className="font-mono text-[10px]">ssh -L 2201:&lt;device-ip&gt;:22 user@host</span>) and enter <span className="font-mono text-[10px]">127.0.0.1</span> with port <span className="font-mono text-[10px]">2201</span>.
                </p>
              </div>
            )}
            {errors.deviceId && <div className="flex items-start gap-2 rounded-[10px] border border-[hsl(var(--destructive)/.24)] bg-[hsl(var(--destructive)/.07)] px-3 py-2.5 text-[12px] text-[hsl(var(--destructive))]" data-testid="status-device-error"><AlertCircle size={15} className="mt-0.5 shrink-0" /> {errors.deviceId}</div>}
            <div className="flex flex-col-reverse gap-3 border-t border-[hsl(var(--border))] pt-5 sm:flex-row sm:justify-end">
              <button type="button" onClick={onClose} className="rounded-full px-5 py-3 text-[13px] font-bold text-[hsl(var(--muted-foreground))] transition-colors hover:bg-[hsl(var(--muted))] hover:text-[hsl(var(--primary))]" data-testid="button-cancel-device">Cancel</button>
              <button type="submit" disabled={isSubmitting} className="inline-flex items-center justify-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 py-3 text-[13px] font-bold text-[hsl(var(--primary-foreground))] transition-all hover:bg-[hsl(184_44%_20%)] disabled:cursor-not-allowed disabled:opacity-55" data-testid="button-add-device">
                {isSubmitting ? <><Loader2 size={15} className="animate-spin" /> {isExternal ? 'Scanning for device' : 'Adding device'}</> : <><CheckCircle2 size={15} /> Add Device</>}
              </button>
            </div>
          </form>
        ) : stage === 'exists_prompt' ? (
          <div className="space-y-6 px-6 py-6 sm:px-8">
            <div className="flex items-start gap-3 rounded-[12px] border border-blue-900/40 bg-blue-950/20 px-4 py-4 text-[13px] text-blue-200 shadow-sm">
              <AlertCircle size={18} className="mt-0.5 shrink-0 text-blue-400" />
              <div>
                <p className="font-semibold text-blue-300">Configuration already exists for this device.</p>
                <p className="mt-1 text-xs text-blue-200/80 leading-relaxed">
                  You can use the stored configuration and normalized device data from a previous audit, or run the live Netmiko connection again to fetch the latest configuration.
                </p>
              </div>
            </div>
            
            <div className="flex flex-col gap-3 pt-2">
              <button 
                type="button" 
                onClick={useExistingConfiguration} 
                disabled={isSubmitting}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600/20 border border-blue-500/30 px-5 py-3 text-[13px] font-bold text-blue-400 transition-colors hover:bg-blue-600/30 disabled:opacity-50"
              >
                {isSubmitting ? <Loader2 size={15} className="animate-spin" /> : null}
                Use Existing Configuration
              </button>
              
              <button 
                type="button" 
                onClick={() => submit(null, true)} 
                disabled={isSubmitting}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[hsl(var(--primary))] px-5 py-3 text-[13px] font-bold text-[hsl(var(--primary-foreground))] transition-colors hover:bg-[hsl(184_44%_20%)] disabled:opacity-50"
              >
                {isSubmitting ? <Loader2 size={15} className="animate-spin" /> : null}
                Run Netmiko Again
              </button>
              
              <button 
                type="button" 
                onClick={() => setStage('form')} 
                className="w-full mt-1 text-[12px] text-[hsl(var(--muted-foreground))] hover:text-[hsl(var(--primary))] transition-colors"
              >
                Go back
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 px-6 py-6 sm:px-8" data-testid="panel-device-discovery">
            <div className={`flex items-start gap-2 rounded-[10px] px-3.5 py-3 text-[12px] leading-5 ${reachable.length > 0 ? 'bg-[hsl(var(--accent)/.2)] text-[hsl(var(--primary))]' : 'border border-[hsl(var(--destructive)/.24)] bg-[hsl(var(--destructive)/.07)] text-[hsl(var(--destructive))]'}`} data-testid="status-discovery-message">
              {reachable.length > 0 ? <RadioTower size={15} className="mt-0.5 shrink-0" /> : <AlertCircle size={15} className="mt-0.5 shrink-0" />}
              <span>{discoveryMessage}</span>
            </div>

            <div className="space-y-2.5 max-h-[280px] overflow-y-auto">
              {discovered.map((candidate) => {
                const isSelected = selectedLabKey === candidate.lab_key;
                return (
                  <button
                    type="button"
                    key={candidate.lab_key}
                    disabled={!candidate.reachable}
                    onClick={() => setSelectedLabKey(candidate.lab_key)}
                    className={`w-full rounded-[12px] border px-3.5 py-3 text-left transition-colors ${isSelected ? 'border-[hsl(var(--primary))] bg-[hsl(var(--accent)/.16)]' : 'border-[hsl(var(--border))] bg-[hsl(var(--background))]'} ${candidate.reachable ? 'cursor-pointer hover:border-[hsl(var(--primary)/.5)]' : 'cursor-not-allowed opacity-55'}`}
                    data-testid={`option-lab-${candidate.lab_key.replace(/\s+/g, '-')}`}
                  >
                    <div className="flex items-start gap-2.5">
                      <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-[8px] bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"><Router size={14} /></span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[13px] font-bold text-[hsl(var(--primary))]">{candidate.model}</span>
                          <span className={`shrink-0 rounded-full px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider ${candidate.reachable ? 'bg-[hsl(var(--accent))] text-[hsl(var(--primary))]' : 'bg-[hsl(var(--muted))] text-[hsl(var(--muted-foreground))]'}`}>
                            {candidate.reachable ? 'reachable' : 'no response'}
                          </span>
                        </div>
                        <div className="mt-1 font-mono text-[10px] text-[hsl(var(--muted-foreground))]">
                          {candidate.host}:{candidate.port} · {candidate.netmiko_device_type}
                          {candidate.detected_hostname ? ` · ${candidate.detected_hostname}` : ''}
                        </div>
                        {candidate.reachable && candidate.identity && <div className="mt-1.5 truncate font-mono text-[10px] text-[hsl(var(--muted-foreground))]">{candidate.identity.split('\n')[0]}</div>}
                        {!candidate.reachable && candidate.error && <div className="mt-1.5 truncate text-[10px] text-[hsl(var(--muted-foreground))]">{candidate.error}</div>}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>

            {stageError && <div className="flex items-start gap-2 rounded-[10px] border border-[hsl(var(--destructive)/.24)] bg-[hsl(var(--destructive)/.07)] px-3 py-2.5 text-[12px] text-[hsl(var(--destructive))]" data-testid="status-discovery-error"><AlertCircle size={15} className="mt-0.5 shrink-0" /> {stageError}</div>}

            <div className="flex flex-col-reverse gap-3 border-t border-[hsl(var(--border))] pt-5 sm:flex-row sm:justify-end">
              <button type="button" onClick={rescan} disabled={isScanning || isContinuing} className="inline-flex items-center justify-center gap-2 rounded-full px-5 py-3 text-[13px] font-bold text-[hsl(var(--muted-foreground))] transition-colors hover:bg-[hsl(var(--muted))] hover:text-[hsl(var(--primary))] disabled:cursor-not-allowed disabled:opacity-55" data-testid="button-rescan-devices">
                {isScanning ? <><Loader2 size={15} className="animate-spin" /> Scanning</> : <><RefreshCw size={15} /> Scan again</>}
              </button>
              <button type="button" onClick={continueToAudit} disabled={!selectedLabKey || isScanning || isContinuing} className="inline-flex items-center justify-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 py-3 text-[13px] font-bold text-[hsl(var(--primary-foreground))] transition-all hover:bg-[hsl(184_44%_20%)] disabled:cursor-not-allowed disabled:opacity-55" data-testid="button-continue-audit">
                {isContinuing ? <><Loader2 size={15} className="animate-spin" /> Opening audit</> : <><CheckCircle2 size={15} /> Continue to audit</>}
              </button>
            </div>
          </div>
        )}
        </div>
      </div>
    </div>
  );
}

function Field({ label, hint, value, error, onChange, testId, placeholder, type = 'text' }: { label: string; hint: string; value: string; error?: string; onChange: (value: string) => void; testId: string; placeholder: string; type?: string }) {
  return (
    <label className="block">
      <span className="flex items-baseline justify-between gap-3 text-[13px] font-bold text-[hsl(var(--primary))]"><span>{label}</span><span className="font-mono text-[9px] font-normal uppercase tracking-wider text-[hsl(var(--muted-foreground))]">{hint}</span></span>
      <input type={type} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} className={`mt-2 h-11 w-full rounded-[9px] border bg-[hsl(var(--background))] px-3.5 text-[13px] text-[hsl(var(--primary))] transition-colors placeholder:text-[hsl(var(--muted-foreground)/.6)] ${error ? 'border-[hsl(var(--destructive))]' : 'border-[hsl(var(--input))] focus:border-[hsl(var(--primary))]'}`} data-testid={testId} />
      {error && <span className="mt-1.5 block text-[11px] text-[hsl(var(--destructive))]" data-testid={`error-${testId.replace('input-', '')}`}>{error}</span>}
    </label>
  );
}
