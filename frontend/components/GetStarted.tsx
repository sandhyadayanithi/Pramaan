import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import {
  ArrowRight,
  Check,
  ChevronRight,
  Cpu,
  Database,
  ExternalLink,
  FileCheck,
  GitCompare,
  Loader2,
  Network,
  ShieldCheck,
  Sparkles,
  Unplug,
} from 'lucide-react';
import { ConnectionConflictDialog } from '@/components/ConnectionConflictDialog';
import { DeviceModal } from '@/components/DeviceModal';
import { DeviceSelector, getDeviceOptionLabel, type DeviceOption } from '@/components/DeviceSelector';
import { checkDeviceConnection, disconnectDevice, getDevice, listDevices } from '@/lib/api';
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
  const [fetchingDeviceId, setFetchingDeviceId] = useState<string | null>(null);
  const [selected, setSelected] = useState<DeviceOption | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<'standard' | 'external'>('external');
  const [successId, setSuccessId] = useState<string | null>(null);
  const [standardNotice, setStandardNotice] = useState(false);
  const [showAlreadyConnected, setShowAlreadyConnected] = useState(false);
  const [conflict, setConflict] = useState<ConnectionCheck | null>(null);
  const [isResolvingConflict, setIsResolvingConflict] = useState(false);
  const [disconnectNotice, setDisconnectNotice] = useState<string | null>(null);

  const fetchLatestDevices = () => {
    setIsLoading(true);
    listDevices()
      .then((data) => {
        console.log('[PRAMAAN-ISCONNECTED-DEBUG] Received raw devices list from backend API:', data);
        const mapped = (data as any[]).map((d) => ({
          ...d,
          is_connected: Boolean(d.is_connected),
        }));
        console.log('[PRAMAAN-ISCONNECTED-DEBUG] Devices list with actual is_connected status:', mapped);
        setDevices(mapped as DeviceOption[]);
      })
      .catch((err) => console.error(err))
      .finally(() => setIsLoading(false));
  };

  useEffect(() => {
    fetchLatestDevices();
    window.addEventListener('focus', fetchLatestDevices);
    return () => window.removeEventListener('focus', fetchLatestDevices);
  }, []);

  /** Connect to a standard device and hand it to the audit workflow. */
  const openAudit = async (deviceId: string) => {
    const fullDevice = await getDevice(deviceId);
    console.log('[PRAMAAN-ISCONNECTED-DEBUG] Full device fetched for audit:', fullDevice);
    sessionStorage.setItem('selectedDevice', JSON.stringify(fullDevice));
    rememberConnectedDevice(deviceId);
    router.push('/chat');
  };

  /** Trigger workflow from Connected Devices section. */
  const handleRunChecksForConnectedDevice = async (device: DeviceOption) => {
    console.log('[PRAMAAN-ISCONNECTED-DEBUG] Connected Devices section: Run Checks triggered for:', device);
    setSelected(device);
    setShowAlreadyConnected(true);
    setFetchingDeviceId(device.device_id);
    setIsFetchingDevice(true);
    try {
      const dbConnectedIds = devices.filter((d) => d.is_connected).map((d) => d.device_id);
      const allConnectedIds = Array.from(new Set([...getConnectedDeviceIds(), ...dbConnectedIds]));

      const check = await checkDeviceConnection(device.device_id, allConnectedIds);
      console.log('[PRAMAAN-ISCONNECTED-DEBUG] checkDeviceConnection result:', check);
      if (check.conflict) {
        setConflict(check);
        return;
      }
      await openAudit(device.device_id);
    } catch (err) {
      console.error(err);
      setStandardNotice(true);
    } finally {
      setIsFetchingDevice(false);
      setFetchingDeviceId(null);
    }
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
      if (conflict.connected_device_id) {
        try {
          await disconnectDevice(conflict.connected_device_id);
        } catch (dbErr) {
          console.error('Failed to update device connection state in DB:', dbErr);
        }
        forgetConnectedDevice(conflict.connected_device_id);
      }
      setPendingDisconnectNotice(conflict.device_id, notice);
      setConflict(null);
      setDisconnectNotice(notice);
      fetchLatestDevices();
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
    fetchLatestDevices();
    window.setTimeout(() => setSuccessId(null), 5200);
  };

  return (
    <section id="get-started" className="relative border-y border-[hsl(var(--border))] bg-[hsl(var(--background))]">
      <div className="mx-auto max-w-[1240px] px-5 py-16 sm:px-8 sm:py-20 lg:px-10 lg:py-24">
        {/* Header */}
        <div className="mb-10 max-w-[650px]">
          <div className="eyebrow mb-4 flex items-center gap-2">
            <span className="size-1.5 rounded-full bg-[hsl(var(--accent-foreground))]" /> Start with one device
          </div>
          <h2 className="font-display text-[clamp(2.2rem,3.8vw,3.8rem)] font-bold leading-[.98] tracking-[-.06em] text-[hsl(var(--primary))]">
            Make your first <span className="text-[hsl(var(--muted-foreground)/.48)]">control visible.</span>
          </h2>
          <p className="mt-4 text-[14px] leading-6 text-[hsl(var(--muted-foreground))]">
            Choose a standard device — a pre-configured reference device that defines your security baseline. Pramaan keeps the first move small, specific, and fully traceable.
          </p>
        </div>

        {/* Connected Devices Section */}
        <div className="mb-8 rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] p-5 shadow-[var(--shadow-sm)] sm:p-7" data-testid="section-connected-devices">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <span className="relative flex size-2.5">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75"></span>
                <span className="relative inline-flex size-2.5 rounded-full bg-emerald-500"></span>
              </span>
              <div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Connected Devices</div>
            </div>
            <span className="rounded-full bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
              {devices.filter((d) => d.is_connected).length} Connected
            </span>
          </div>
          <p className="mb-5 text-[12px] leading-5 text-[hsl(var(--muted-foreground))]">
            Active devices with established baseline connections. Click to run automated compliance checks.
          </p>

          {devices.filter((d) => d.is_connected).length === 0 ? (
            <div className="rounded-[12px] border border-dashed border-[hsl(var(--border))] bg-[hsl(var(--accent)/.04)] p-6 text-center text-[12px] text-[hsl(var(--muted-foreground))]">
              No connected devices yet. Successfully audit a standard or external device to establish a baseline connection.
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {devices
                .filter((d) => d.is_connected)
                .map((device) => {
                  const isThisFetching = fetchingDeviceId === device.device_id;
                  return (
                    <div
                      key={device.device_id}
                      className="flex flex-col justify-between rounded-[14px] border border-[hsl(var(--border))] bg-[hsl(var(--background))] p-4 transition-all hover:border-[hsl(var(--primary)/.4)] hover:shadow-sm"
                      data-testid={`connected-device-card-${device.device_id}`}
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[12px] font-bold text-[hsl(var(--primary))] truncate">
                            {getDeviceOptionLabel(device)}
                          </span>
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
                            <span className="size-1.5 rounded-full bg-emerald-500" />
                            Connected
                          </span>
                        </div>
                        <div className="mt-1 font-mono text-[10px] text-[hsl(var(--muted-foreground))]">
                          ID: {device.device_id} • Type: {device.device_type}
                        </div>
                      </div>
                      <button
                        type="button"
                        disabled={isLoading || isFetchingDevice}
                        onClick={() => handleRunChecksForConnectedDevice(device)}
                        className={`mt-4 inline-flex items-center justify-center gap-1.5 rounded-full px-3.5 py-2 text-[11px] font-bold transition-all ${
                          isThisFetching
                            ? 'bg-[hsl(var(--primary)/.7)] text-[hsl(var(--primary-foreground))] cursor-wait'
                            : 'bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))] hover:-translate-y-0.5 hover:bg-[hsl(184_44%_20%)]'
                        }`}
                        data-testid={`button-run-checks-${device.device_id}`}
                      >
                        {isThisFetching ? (
                          <>
                            Connecting...
                            <Loader2 size={13} className="animate-spin" />
                          </>
                        ) : (
                          <>
                            Run Checks
                            <ArrowRight size={13} />
                          </>
                        )}
                      </button>
                    </div>
                  );
                })}
            </div>
          )}
        </div>

        {/* Two-Column Section: Left Standard Devices | Right Audit an External Device */}
        <div className="mb-10 grid gap-6 lg:grid-cols-2">
          {/* Left: Standard Devices */}
          <div id="standard-devices" className="flex flex-col justify-between rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] p-5 shadow-[var(--shadow-sm)] sm:p-7">
            <div>
              <div className="mb-6">
                <div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Select a standard device</div>
                <div className="mt-1 text-[12px] text-[hsl(var(--muted-foreground))]">Choose the pre-configured device you want to connect.</div>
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
                    const dbConnectedIds = devices.filter((d) => d.is_connected).map((d) => d.device_id);
                    const allConnectedIds = Array.from(new Set([...getConnectedDeviceIds(), ...dbConnectedIds]));

                    // Connecting to this device may clash with one already connected.
                    const check = await checkDeviceConnection(selected.device_id, allConnectedIds);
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
                  <><Check size={14} className="text-[hsl(var(--accent-foreground))]" /> {getDeviceOptionLabel(selected)} failed to load</>
                ) : selected ? (
                  <><Check size={14} className="text-[hsl(var(--accent-foreground))]" /> {getDeviceOptionLabel(selected)} selected</>
                ) : (
                  'Select one option to continue'
                )}
              </div>
            </div>
          </div>

          {/* Right: Audit an External Device */}
          <div className="flex flex-col justify-between rounded-[20px] border border-dashed border-[hsl(var(--primary)/.24)] bg-[hsl(var(--accent)/.08)] p-5 sm:p-7">
            <div>
              <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
                <div className="flex items-start gap-3">
                  <span className="grid size-9 shrink-0 place-items-center rounded-[9px] bg-[hsl(var(--accent))] text-[hsl(var(--primary))]"><ExternalLink size={17} /></span>
                  <div>
                    <div className="font-display text-[16px] font-bold text-[hsl(var(--primary))]">Audit an External Device</div>
                    <p className="mt-1.5 max-w-[480px] text-[12px] leading-5 text-[hsl(var(--muted-foreground))]">Have your own network device? Connect a live network device you own.</p>
                  </div>
                </div>
                <button type="button" onClick={() => { setModalMode('external'); setModalOpen(true); }} className="inline-flex shrink-0 items-center justify-center gap-2 rounded-full border border-[hsl(var(--primary)/.2)] bg-[hsl(var(--card)/.55)] px-4 py-2.5 text-[11px] font-bold text-[hsl(var(--primary))] transition-all hover:-translate-y-0.5 hover:bg-[hsl(var(--card))]" data-testid="button-configure-external">
                  Add External Device
                </button>
              </div>
            </div>
            <div className="mt-6 flex items-start gap-2 rounded-[10px] bg-[hsl(var(--accent)/.18)] px-3.5 py-3 text-[12px] font-semibold leading-5 text-[hsl(var(--primary))]" data-testid="status-external-supported">
              <Sparkles size={15} className="mt-0.5 shrink-0" />
              Pramaan uses Netmiko to connect to the external device, pull its live running configuration, and evaluate it against the same security policy.
            </div>
          </div>
        </div>

        {/* Horizontal Pramaan User Flow Map */}
        <div id="pramaan-flow-map" className="rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] p-6 shadow-[var(--shadow-sm)] sm:p-8" data-testid="section-pramaan-user-flow">
          <div className="mb-6 flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="eyebrow mb-1.5 flex items-center gap-2 text-[10px]">
                <span className="size-1.5 rounded-full bg-[hsl(var(--accent-foreground))]" /> Automated Pipeline
              </div>
              <h3 className="font-display text-[18px] font-bold text-[hsl(var(--primary))]">
                Pramaan Audit Lifecycle Flow Map
              </h3>
            </div>
            <span className="font-mono text-[11px] font-semibold text-[hsl(var(--muted-foreground))]">
              Step-by-Step User Flow
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            {[
              {
                step: '01',
                title: 'Choose Device',
                desc: 'Select standard baseline or external target device',
                icon: Cpu,
              },
              {
                step: '02',
                title: 'Connect',
                desc: 'Establish SSH & Netmiko network channel',
                icon: Network,
              },
              {
                step: '03',
                title: 'Collect Configuration',
                desc: 'Extract live running CLI & OS evidence',
                icon: Database,
              },
              {
                step: '04',
                title: 'Analyze & Compare',
                desc: 'Normalize & match against security dictionary',
                icon: GitCompare,
              },
              {
                step: '05',
                title: 'Review Results',
                desc: 'Evaluate Pass, Contradiction & Unverified items',
                icon: ShieldCheck,
              },
              {
                step: '06',
                title: 'Remediate / Report',
                desc: 'Process decisions & generate compliance report',
                icon: FileCheck,
              },
            ].map((item, idx, array) => {
              const IconComponent = item.icon;
              return (
                <div
                  key={item.step}
                  className="relative flex flex-col justify-between rounded-[14px] border border-[hsl(var(--border))] bg-[hsl(var(--background))] p-4 transition-all hover:border-[hsl(var(--primary)/.35)] hover:shadow-sm"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-bold text-[hsl(var(--accent-foreground))]">
                        STEP {item.step}
                      </span>
                      <span className="grid size-7 place-items-center rounded-lg bg-[hsl(var(--accent)/.15)] text-[hsl(var(--primary))]">
                        <IconComponent size={14} />
                      </span>
                    </div>
                    <div className="mt-3 font-display text-[13px] font-bold text-[hsl(var(--primary))]">
                      {item.title}
                    </div>
                    <p className="mt-1 text-[11px] leading-4 text-[hsl(var(--muted-foreground))]">
                      {item.desc}
                    </p>
                  </div>
                  {idx < array.length - 1 && (
                    <div className="hidden lg:absolute lg:-right-3 lg:top-1/2 lg:z-10 lg:-translate-y-1/2 lg:block">
                      <span className="grid size-6 place-items-center rounded-full bg-[hsl(var(--background))] border border-[hsl(var(--border))] text-[hsl(var(--muted-foreground))] shadow-xs">
                        <ChevronRight size={12} />
                      </span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Dialogs and Toasts */}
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
