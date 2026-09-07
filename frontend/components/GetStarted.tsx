import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Check, ExternalLink, Sparkles, Unplug } from 'lucide-react';
import { ConnectionConflictDialog } from '@/components/ConnectionConflictDialog';
import { DeviceModal } from '@/components/DeviceModal';
import { DeviceSelector, type DeviceOption } from '@/components/DeviceSelector';
import { checkDeviceConnection, getDevice, listDevices } from '@/lib/api';
import {
  forgetConnectedDevice,
  getConnectedDeviceIds,
  rememberConnectedDevice,
  setPendingDisconnectNotice,
} from '@/lib/connections';
import type { ConnectionCheck } from '@/types';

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
  const [showAlreadyConnected, setShowAlreadyConnected] = useState(false);
  const [conflict, setConflict] = useState<ConnectionCheck | null>(null);
  const [isResolvingConflict, setIsResolvingConflict] = useState(false);
  const [disconnectNotice, setDisconnectNotice] = useState<string | null>(null);

  useEffect(() => {
    listDevices()
      .then((data) => {
        console.log('[PRAMAAN-ISCONNECTED-DEBUG] Received raw devices list from backend API:', data);
        const connectedIds = getConnectedDeviceIds();
        const merged = (data as any[]).map((d) => ({
          ...d,
          is_connected: Boolean(d.is_connected || connectedIds.includes(d.device_id)),
        }));
        console.log('[PRAMAAN-ISCONNECTED-DEBUG] Devices list with merged is_connected status:', merged);
        setDevices(merged as DeviceOption[]);
      })
      .catch((err) => console.error(err))
      .finally(() => setIsLoading(false));
  }, []);

  /** Connect to a standard device and hand it to the audit workflow. */
  const openAudit = async (deviceId: string) => {
    const fullDevice = await getDevice(deviceId);
    console.log('[PRAMAAN-ISCONNECTED-DEBUG] Full device fetched for audit:', fullDevice);
    sessionStorage.setItem('selectedDevice', JSON.stringify(fullDevice));
    rememberConnectedDevice(deviceId);
    router.push('/chat');
  };

  /** Y - the recommended device's configuration coexists with the live connection. */
  const acceptRecommendedDevice = async () => {
    if (!conflict?.recommended_device_id) return;
    setIsResolvingConflict(true);
    try {
      await openAudit(conflict.recommended_device_id);
      setConflict(null);
    } catch (err) {
      console.error(err);
      setStandardNotice(true);
      setConflict(null);
    } finally {
      setIsResolvingConflict(false);
    }
  };

  /**
   * N - keep the chosen device, which means dropping the connection it conflicts with.
   * The same notice is raised again once its apply/reject pass finishes.
   */
  const declineRecommendedDevice = async () => {
    if (!conflict) return;
    setIsResolvingConflict(true);
    try {
      const notice = conflict.disconnect_notice ?? `${conflict.connected_device_label} disconnected`;
      if (conflict.connected_device_id) forgetConnectedDevice(conflict.connected_device_id);
      setPendingDisconnectNotice(conflict.device_id, notice);
      setConflict(null);
      setDisconnectNotice(notice);
      await new Promise((resolve) => window.setTimeout(resolve, 1600));
      await openAudit(conflict.device_id);
    } catch (err) {
      console.error(err);
      setStandardNotice(true);
    } finally {
      setIsResolvingConflict(false);
      setDisconnectNotice(null);
    }
  };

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
          <p className="mt-6 max-w-[350px] text-[14px] leading-6 text-[hsl(var(--muted-foreground))]">Choose a standard device — a pre-configured reference device that defines your security baseline. Pramaan keeps the first move small, specific, and fully traceable.</p>

        </div>
        <div className="rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] p-5 shadow-[var(--shadow-sm)] sm:p-7">
          <div className="mb-6 flex items-center justify-between">
            <div><div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Select a standard device</div><div className="mt-1 text-[12px] text-[hsl(var(--muted-foreground))]">A reference device that defines your security baseline.</div></div>
            <span className="font-mono text-[10px] text-[hsl(var(--muted-foreground))]">01 / 02</span>
          </div>
          <DeviceSelector
            devices={devices}
            isLoading={isLoading || isFetchingDevice}
            showAlreadyConnected={showAlreadyConnected}
            selected={selected}
            onSelect={(device) => { 
              console.log('[PRAMAAN-ISCONNECTED-DEBUG] onSelect triggered with device:', device);
              setSelected(device); 
              setStandardNotice(false); 
              setShowAlreadyConnected(false);
            }}
            onChoose={async () => {
              if (!selected) return;
              console.log('[PRAMAAN-ISCONNECTED-DEBUG] onChoose triggered:', {
                device_id: selected.device_id,
                is_connected: selected.is_connected,
                showAlreadyConnected: showAlreadyConnected,
                exactDeviceObject: selected,
              });

              if (selected.is_connected && !showAlreadyConnected) {
                console.log('[PRAMAAN-ISCONNECTED-DEBUG] Branch EXECUTED: PAUSE (is_connected=true, showAlreadyConnected=false)');
                setShowAlreadyConnected(true);
                return;
              }

              if (selected.is_connected && showAlreadyConnected) {
                console.log('[PRAMAAN-ISCONNECTED-DEBUG] Branch EXECUTED: RUN CHECKS ANYWAY (is_connected=true, showAlreadyConnected=true)');
              } else {
                console.log('[PRAMAAN-ISCONNECTED-DEBUG] Branch EXECUTED: NORMAL FLOW (is_connected=false)');
              }

              setIsFetchingDevice(true);
              try {
                // Connecting to this device may clash with one already connected.
                const check = await checkDeviceConnection(selected.device_id, getConnectedDeviceIds());
                console.log('[PRAMAAN-ISCONNECTED-DEBUG] checkDeviceConnection result:', check);
                if (check.conflict) {
                  console.log('[PRAMAAN-ISCONNECTED-DEBUG] Conflict detected, opening conflict dialog');
                  setConflict(check);
                  return;
                }
                await openAudit(selected.device_id);
              } catch (err) {
                console.error(err);
                setStandardNotice(true);
              } finally {
                setIsFetchingDevice(false);
                setShowAlreadyConnected(false);
              }
            }}
          />
          <div className="mt-5 flex items-center gap-2 text-[11px] text-[hsl(var(--muted-foreground))]">
            {showAlreadyConnected ? (
              <><Check size={14} className="text-green-500" /> <span className="text-green-500 font-bold">Already Connected / Already Compatible</span></>
            ) : standardNotice && selected ? (
              <><Check size={14} className="text-[hsl(var(--accent-foreground))]" /> {selected.vendor} {selected.model} failed to load</>
            ) : selected ? (
              <><Check size={14} className="text-[hsl(var(--accent-foreground))]" /> {selected.vendor} {selected.model} selected</>
            ) : (
              'Select one option to continue'
            )}
          </div>
        </div>
        <div className="rounded-[20px] border border-dashed border-[hsl(var(--primary)/.24)] bg-[hsl(var(--accent)/.08)] p-5 sm:p-7 lg:col-start-2">
          <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
            <div className="flex items-start gap-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-[9px] bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"><ExternalLink size={17} /></span>
              <div>
                <div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Audit an External Device</div>
                <p className="mt-1.5 max-w-[480px] text-[12px] leading-5 text-[hsl(var(--muted-foreground))]">Have your own network device? Connect a live network device you own — Pramaan pulls its configuration over SSH and audits it against the same security policy.</p>
              </div>
            </div>
            <button type="button" onClick={() => { setModalMode('external'); setModalOpen(true); }} className="inline-flex shrink-0 items-center justify-center gap-2 rounded-full border border-[hsl(var(--primary)/.2)] bg-[hsl(var(--card)/.55)] px-4 py-2.5 text-[11px] font-bold text-[hsl(var(--primary))] transition-all hover:-translate-y-0.5 hover:bg-[hsl(var(--card))]" data-testid="button-configure-external">
              Add External Device
            </button>
          </div>
          <div className="mt-4 flex items-start gap-2 rounded-[10px] bg-[hsl(var(--accent)/.18)] px-3.5 py-3 text-[12px] font-semibold leading-5 text-[hsl(var(--primary))]" data-testid="status-external-supported"><Sparkles size={15} className="mt-0.5 shrink-0" /> Pramaan connects over SSH, pulls the live running configuration, and evaluates it against the security dictionary — the same pipeline as a standard device.</div>
        </div>
      </div>
      {successId && <div className="fixed bottom-5 right-5 z-30 flex max-w-[340px] items-start gap-3 rounded-[13px] border border-[hsl(var(--accent)/.45)] bg-[hsl(var(--primary))] px-4 py-3.5 text-[hsl(var(--primary-foreground))] shadow-[0_18px_45px_hsl(184_44%_14%/.25)]" role="status" data-testid="status-device-success"><span className="grid size-7 shrink-0 place-items-center rounded-full bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"><Check size={14} strokeWidth={3} /></span><div><div className="text-[12px] font-bold">Device added successfully</div><div className="mt-1 font-mono text-[10px] text-[hsl(var(--primary-foreground)/.6)]">{successId} is ready for review.</div></div></div>}
      <ConnectionConflictDialog
        check={conflict}
        requestedDeviceLabel={selected ? `${selected.vendor} ${selected.device_type}` : 'this device'}
        isBusy={isResolvingConflict}
        onAccept={acceptRecommendedDevice}
        onDecline={declineRecommendedDevice}
      />
      {disconnectNotice && <div className="fixed inset-0 z-50 grid place-items-center bg-[hsl(var(--primary)/.47)] p-4 backdrop-blur-[5px]" role="alert" data-testid="status-connection-disconnected"><div className="flex max-w-[360px] items-start gap-3 rounded-[14px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] px-5 py-4 shadow-[0_30px_90px_hsl(184_44%_14%/.28)]"><span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-[hsl(var(--destructive)/.1)] text-[hsl(var(--destructive))]"><Unplug size={15} /></span><div><div className="text-[13px] font-bold text-[hsl(var(--primary))]">{disconnectNotice}</div><div className="mt-1 text-[11px] text-[hsl(var(--muted-foreground))]">Opening the audit for the selected device.</div></div></div></div>}
      <DeviceModal open={modalOpen} mode={modalMode} standardDevice={modalMode === 'standard' && selected ? { name: selected.model, vendor: selected.vendor } : null} onClose={() => setModalOpen(false)} onSuccess={handleSuccess} />
    </section>
  );
}