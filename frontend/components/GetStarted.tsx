import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Check, ExternalLink, Shield, Sparkles } from 'lucide-react';
import { DeviceModal } from '@/components/DeviceModal';
import { DeviceSelector, type DeviceOption } from '@/components/DeviceSelector';

export function GetStarted() {
  const router = useRouter();
  const [devices, setDevices] = useState<DeviceOption[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isFetchingDevice, setIsFetchingDevice] = useState(false);
  const [selected, setSelected] = useState<DeviceOption | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<'standard' | 'external'>('external');
  const [successId, setSuccessId] = useState<string | null>(null);
  const [standardNotice, setStandardNotice] = useState(false);

  useEffect(() => {
    async function fetchDevices() {
      try {
        const res = await fetch('http://127.0.0.1:8000/api/devices');
        if (!res.ok) throw new Error('Failed to fetch devices');
        const data = await res.json();
        setDevices(data);
      } catch (err) {
        console.error(err);
      } finally {
        setIsLoading(false);
      }
    }
    fetchDevices();
  }, []);

  const handleSuccess = (deviceId: string) => {
    setSuccessId(deviceId);
    window.setTimeout(() => setSuccessId(null), 5200);
  };

  return (
    <section id="get-started" className="relative border-y border-[hsl(var(--border))] bg-[hsl(var(--background))]">
      <div className="mx-auto grid max-w-[1240px] gap-12 px-5 py-20 sm:px-8 sm:py-24 lg:grid-cols-[.72fr_1.28fr] lg:gap-20 lg:px-10 lg:py-28">
        <div>
          <div className="eyebrow mb-5 flex items-center gap-2"><span className="size-1.5 rounded-full bg-[hsl(var(--accent-foreground))]" /> Start with one device</div>
          <h2 className="font-display text-[clamp(2.4rem,4vw,4rem)] font-bold leading-[.97] tracking-[-.065em] text-[hsl(var(--primary))]">Make your first<br /><span className="text-[hsl(var(--muted-foreground)/.48)]">control visible.</span></h2>
          <p className="mt-6 max-w-[350px] text-[14px] leading-6 text-[hsl(var(--muted-foreground))]">Choose a standard device to define your starting point. Pramaan keeps the first move small, specific, and fully traceable.</p>
          <div className="mt-9 flex items-center gap-3 border-t border-[hsl(var(--border))] pt-5">
            <div className="grid size-9 place-items-center rounded-full bg-[hsl(var(--accent)/.25)] text-[hsl(var(--primary))]"><Shield size={16} /></div>
            <div><div className="font-mono text-[10px] uppercase tracking-wider text-[hsl(var(--primary))]">private by default</div><div className="mt-1 text-[11px] text-[hsl(var(--muted-foreground))]">No credentials required to get started.</div></div>
          </div>
        </div>
        <div className="rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] p-5 shadow-[var(--shadow-sm)] sm:p-7">
          <div className="mb-6 flex items-center justify-between">
            <div><div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Select a standard device</div><div className="mt-1 text-[12px] text-[hsl(var(--muted-foreground))]">You can add more devices later.</div></div>
            <span className="font-mono text-[10px] text-[hsl(var(--muted-foreground))]">01 / 02</span>
          </div>
          <DeviceSelector
            devices={devices}
            isLoading={isLoading || isFetchingDevice}
            selected={selected}
            onSelect={(device) => { setSelected(device); setStandardNotice(false); }}
            onChoose={async () => {
              if (!selected) return;
              setIsFetchingDevice(true);
              try {
                const res = await fetch(`http://127.0.0.1:8000/api/devices/${selected.device_id}`);
                if (!res.ok) throw new Error('Failed to fetch device details');
                const fullDevice = await res.json();
                sessionStorage.setItem('selectedDevice', JSON.stringify(fullDevice));
                router.push('/chat');
              } catch (err) {
                console.error(err);
                setStandardNotice(true);
              } finally {
                setIsFetchingDevice(false);
              }
            }}
          />
          <div className="mt-5 flex items-center gap-2 text-[11px] text-[hsl(var(--muted-foreground))]">
            {standardNotice && selected ? <><Check size={14} className="text-[hsl(var(--accent-foreground))]" /> {selected.vendor} {selected.model} failed to load</> : selected ? <><Check size={14} className="text-[hsl(var(--accent-foreground))]" /> {selected.vendor} {selected.model} selected</> : 'Select one option to continue'}
          </div>
        </div>
        <div className="rounded-[20px] border border-dashed border-[hsl(var(--primary)/.24)] bg-[hsl(var(--accent)/.08)] p-5 sm:p-7 lg:col-start-2">
          <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
            <div className="flex items-start gap-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-[9px] bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"><ExternalLink size={17} /></span>
              <div>
                <div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Configure External Device</div>
                <p className="mt-1.5 max-w-[480px] text-[12px] leading-5 text-[hsl(var(--muted-foreground))]">Have your own network device? Connect a supported external device for configuration-based security auditing.</p>
              </div>
            </div>
            <button type="button" onClick={() => { setModalMode('external'); setModalOpen(true); }} className="inline-flex shrink-0 items-center justify-center gap-2 rounded-full border border-[hsl(var(--primary)/.2)] bg-[hsl(var(--card)/.55)] px-4 py-2.5 text-[11px] font-bold text-[hsl(var(--primary))] transition-all hover:-translate-y-0.5 hover:bg-[hsl(var(--card))]" data-testid="button-configure-external">
              Configure External Device
            </button>
          </div>
          <div className="mt-4 flex items-center gap-2 rounded-[10px] bg-[hsl(var(--accent)/.18)] px-3.5 py-3 text-[12px] font-semibold text-[hsl(var(--primary))]" data-testid="status-coming-soon"><Sparkles size={15} /> Coming Soon — external device support is on the way.</div>
        </div>
      </div>
      {successId && <div className="fixed bottom-5 right-5 z-30 flex max-w-[340px] items-start gap-3 rounded-[13px] border border-[hsl(var(--accent)/.45)] bg-[hsl(var(--primary))] px-4 py-3.5 text-[hsl(var(--primary-foreground))] shadow-[0_18px_45px_hsl(184_44%_14%/.25)]" role="status" data-testid="status-device-success"><span className="grid size-7 shrink-0 place-items-center rounded-full bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"><Check size={14} strokeWidth={3} /></span><div><div className="text-[12px] font-bold">Device added successfully</div><div className="mt-1 font-mono text-[10px] text-[hsl(var(--primary-foreground)/.6)]">{successId} is ready for review.</div></div></div>}
      <DeviceModal open={modalOpen} mode={modalMode} standardDevice={modalMode === 'standard' ? selected : null} onClose={() => setModalOpen(false)} onSuccess={handleSuccess} />
    </section>
  );
}