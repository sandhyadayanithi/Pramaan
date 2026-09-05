import { AlertTriangle, Loader2 } from 'lucide-react';
import type { ConnectionCheck } from '@/types';

type ConnectionConflictDialogProps = {
  check: ConnectionCheck | null;
  requestedDeviceLabel: string;
  isBusy: boolean;
  /** Y - audit the recommended device instead. */
  onAccept: () => void;
  /** N - keep the requested device and drop the conflicting connection. */
  onDecline: () => void;
};

/**
 * Raised when the configuration of the device the admin just chose cannot be applied
 * while an already-connected device stays connected. Y switches to the recommended
 * device, N keeps the chosen one and drops the existing connection.
 */
export function ConnectionConflictDialog({
  check,
  requestedDeviceLabel,
  isBusy,
  onAccept,
  onDecline,
}: ConnectionConflictDialogProps) {
  if (!check?.conflict) return null;

  return (
    <div
      className="fixed inset-0 z-40 grid place-items-center bg-[hsl(var(--primary)/.47)] p-4 backdrop-blur-[5px]"
      role="presentation"
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="connection-conflict-title"
        className="w-full max-w-[520px] overflow-hidden rounded-[20px] border border-[hsl(var(--card-border))] bg-[hsl(var(--card))] shadow-[0_30px_90px_hsl(184_44%_14%/.28)]"
        data-testid="dialog-connection-conflict"
      >
        <div className="flex items-start gap-3 border-b border-[hsl(var(--border))] px-6 py-5 sm:px-8">
          <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-[9px] bg-[hsl(var(--destructive)/.1)] text-[hsl(var(--destructive))]">
            <AlertTriangle size={17} />
          </span>
          <div>
            <div className="eyebrow mb-2 text-[hsl(var(--muted-foreground))]">device registry / connection conflict</div>
            <h2
              id="connection-conflict-title"
              className="font-display text-2xl font-bold tracking-[-.04em] text-[hsl(var(--primary))]"
            >
              Configuration conflict
            </h2>
          </div>
        </div>

        <div className="space-y-4 px-6 py-6 sm:px-8">
          <p className="text-[13px] leading-6 text-[hsl(var(--primary))]" data-testid="text-conflict-message">
            {check.message}
          </p>

          {check.conflicting_settings.length > 0 && (
            <div className="rounded-[12px] border border-[hsl(var(--border))] bg-[hsl(var(--accent)/.07)] p-4">
              <div className="font-mono text-[10px] uppercase tracking-[.14em] text-[hsl(var(--muted-foreground))]">
                conflicting settings
              </div>
              <div className="mt-3 space-y-2">
                {check.conflicting_settings.map((setting) => (
                  <div key={setting.setting} className="grid grid-cols-[1fr_auto] gap-2 text-[12px]">
                    <span className="font-mono text-[hsl(var(--primary))]">{setting.setting}</span>
                    <span className="font-mono text-[11px] text-[hsl(var(--muted-foreground))]">
                      {check.connected_device_label}: {String(setting.connected_value)} ·{' '}
                      {requestedDeviceLabel}: {String(setting.requested_value)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-col-reverse gap-3 border-t border-[hsl(var(--border))] pt-5 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={onDecline}
              disabled={isBusy}
              className="rounded-full px-5 py-3 text-[13px] font-bold text-[hsl(var(--muted-foreground))] transition-colors hover:bg-[hsl(var(--muted))] hover:text-[hsl(var(--primary))] disabled:cursor-not-allowed disabled:opacity-55"
              data-testid="button-conflict-no"
            >
              N &mdash; Continue with {requestedDeviceLabel}
            </button>
            <button
              type="button"
              onClick={onAccept}
              disabled={isBusy}
              className="inline-flex items-center justify-center gap-2 rounded-full bg-[hsl(var(--primary))] px-5 py-3 text-[13px] font-bold text-[hsl(var(--primary-foreground))] transition-all hover:bg-[hsl(184_44%_20%)] disabled:cursor-not-allowed disabled:opacity-55"
              data-testid="button-conflict-yes"
            >
              {isBusy ? <Loader2 size={15} className="animate-spin" /> : null}
              Y &mdash; Choose {check.recommended_device_label}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
