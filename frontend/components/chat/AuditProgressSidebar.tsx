'use client';

import React from 'react';
import {
  Activity,
  CheckCircle2,
  XCircle,
  Clock,
  Shield,
  Layers,
  Server,
  Lock,
  Cpu,
} from 'lucide-react';
import { AuditFinding, FindingDecision } from '@/types/audit';
import { MOCK_ENVIRONMENT, MOCK_FRAMEWORK } from '@/lib/mockAuditData';

interface AuditProgressSidebarProps {
  findings: AuditFinding[];
  decisions: Record<string, FindingDecision>;
  currentIndex: number;
  isProcessing: boolean;
}

export function AuditProgressSidebar({
  findings,
  decisions,
  currentIndex,
  isProcessing,
}: AuditProgressSidebarProps) {
  const total = findings.length;
  const completedCount = Object.keys(decisions).length;
  const acceptedCount = Object.values(decisions).filter((d) => d.decision === 'accept').length;
  const rejectedCount = Object.values(decisions).filter((d) => d.decision === 'reject').length;
  const pendingCount = total - completedCount;

  const progressPercentage = Math.round((completedCount / total) * 100);

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'CRITICAL':
        return 'bg-rose-500 text-rose-300';
      case 'HIGH':
        return 'bg-orange-500 text-orange-300';
      case 'MEDIUM':
        return 'bg-amber-500 text-amber-300';
      case 'LOW':
      default:
        return 'bg-blue-500 text-blue-300';
    }
  };

  return (
    <aside className="space-y-4">
      {/* Audit Progress Card */}
      <div className="rounded-xl border border-zinc-800/80 bg-zinc-900/80 p-5 backdrop-blur-md shadow-lg">
        <div className="flex items-center justify-between border-b border-zinc-800/80 pb-3">
          <div className="flex items-center gap-2">
            <Activity size={16} className="text-emerald-400" />
            <h3 className="font-bold text-sm text-zinc-100 font-mono uppercase tracking-wider">
              Audit Progress
            </h3>
          </div>
          <span className="font-mono text-xs font-semibold text-emerald-400">
            {progressPercentage}%
          </span>
        </div>

        {/* Progress Bar */}
        <div className="mt-4">
          <div className="flex items-center justify-between text-xs font-mono text-zinc-400 mb-1.5">
            <span>Progress:</span>
            <span className="text-zinc-200 font-bold">
              {completedCount} / {total} Findings Reviewed
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-zinc-950 overflow-hidden border border-zinc-800">
            <div
              className="h-full bg-gradient-to-r from-emerald-600 to-emerald-400 transition-all duration-500 ease-out"
              style={{ width: `${progressPercentage}%` }}
            />
          </div>
        </div>

        {/* Real-time Counts */}
        <div className="mt-5 grid grid-cols-3 gap-2 text-center font-mono">
          <div className="rounded-lg border border-emerald-950/60 bg-emerald-950/20 p-2.5">
            <div className="text-[10px] text-emerald-400 uppercase font-semibold flex items-center justify-center gap-1">
              <CheckCircle2 size={11} />
              <span>Accepted</span>
            </div>
            <div className="text-lg font-bold text-emerald-300 mt-0.5">{acceptedCount}</div>
          </div>

          <div className="rounded-lg border border-rose-950/60 bg-rose-950/20 p-2.5">
            <div className="text-[10px] text-rose-400 uppercase font-semibold flex items-center justify-center gap-1">
              <XCircle size={11} />
              <span>Rejected</span>
            </div>
            <div className="text-lg font-bold text-rose-300 mt-0.5">{rejectedCount}</div>
          </div>

          <div className="rounded-lg border border-zinc-800 bg-zinc-950/50 p-2.5">
            <div className="text-[10px] text-zinc-400 uppercase font-semibold flex items-center justify-center gap-1">
              <Clock size={11} />
              <span>Pending</span>
            </div>
            <div className="text-lg font-bold text-zinc-300 mt-0.5">{pendingCount}</div>
          </div>
        </div>
      </div>

      {/* Target Devices / Workflow Step Navigator */}
      <div className="rounded-xl border border-zinc-800/80 bg-zinc-900/80 p-5 backdrop-blur-md shadow-lg">
        <div className="flex items-center justify-between border-b border-zinc-800/80 pb-3 mb-3">
          <div className="flex items-center gap-2">
            <Layers size={16} className="text-zinc-400" />
            <h3 className="font-bold text-xs text-zinc-200 font-mono uppercase tracking-wider">
              Control Sequence
            </h3>
          </div>
          <span className="text-[11px] font-mono text-zinc-500">5 Devices</span>
        </div>

        <div className="space-y-2">
          {findings.map((item, idx) => {
            const isItemCompleted = !!decisions[item.id];
            const isItemCurrent = idx === currentIndex && !isItemCompleted;
            const isItemAccepted = decisions[item.id]?.decision === 'accept';

            return (
              <div
                key={item.id}
                className={`flex items-center justify-between rounded-lg p-2.5 transition-all text-xs font-mono border ${
                  isItemCurrent
                    ? 'border-emerald-500/50 bg-emerald-950/20 text-zinc-100 shadow-[0_0_15px_rgba(16,185,129,0.1)]'
                    : isItemCompleted
                    ? 'border-zinc-800/60 bg-zinc-950/40 text-zinc-400'
                    : 'border-transparent bg-zinc-950/20 text-zinc-600'
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className={`h-2 w-2 rounded-full flex-shrink-0 ${
                      isItemCompleted
                        ? isItemAccepted
                          ? 'bg-emerald-400'
                          : 'bg-rose-400'
                        : isItemCurrent
                        ? 'bg-emerald-400 animate-pulse'
                        : 'bg-zinc-700'
                    }`}
                  />
                  <div className="truncate">
                    <div className="font-bold truncate text-zinc-200">{item.resourceName}</div>
                    <div className="text-[10px] text-zinc-400 truncate">{item.vendor}</div>
                  </div>
                </div>

                <div className="flex items-center gap-1.5 flex-shrink-0">
                  <span
                    className={`text-[9px] px-1.5 py-0.5 rounded font-bold uppercase ${
                      item.severity === 'CRITICAL'
                        ? 'bg-rose-950 text-rose-300 border border-rose-800/60'
                        : item.severity === 'HIGH'
                        ? 'bg-orange-950 text-orange-300 border border-orange-800/60'
                        : 'bg-amber-950 text-amber-300 border border-amber-800/60'
                    }`}
                  >
                    {item.severity}
                  </span>

                  {isItemCompleted && (
                    <span className="text-xs">
                      {isItemAccepted ? (
                        <CheckCircle2 size={13} className="text-emerald-400" />
                      ) : (
                        <XCircle size={13} className="text-rose-400" />
                      )}
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Compliance Metadata Widget */}
      <div className="rounded-xl border border-zinc-800/80 bg-zinc-950/60 p-4 text-xs font-mono space-y-2 text-zinc-400">
        <div className="text-[10px] uppercase font-bold text-zinc-400 tracking-wider flex items-center gap-1.5">
          <Shield size={12} className="text-emerald-400" />
          <span>Operational Metadata</span>
        </div>

        <div className="space-y-1.5 text-[11px] pt-1">
          <div className="flex justify-between">
            <span className="text-zinc-500">Target Env:</span>
            <span className="text-zinc-300 font-semibold truncate max-w-[170px]">
              {MOCK_ENVIRONMENT}
            </span>
          </div>

          <div className="flex justify-between">
            <span className="text-zinc-500">Framework:</span>
            <span className="text-zinc-300 font-semibold truncate max-w-[170px]">
              NIST 800-53 / CIS 4.1
            </span>
          </div>

          <div className="flex justify-between">
            <span className="text-zinc-500">Ledger Status:</span>
            <span className="text-emerald-400 font-semibold flex items-center gap-1">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              SYNCHRONIZED
            </span>
          </div>

          <div className="flex justify-between">
            <span className="text-zinc-500">Integrity Check:</span>
            <span className="text-zinc-300">SHA-256 Verified</span>
          </div>
        </div>
      </div>
    </aside>
  );
}
