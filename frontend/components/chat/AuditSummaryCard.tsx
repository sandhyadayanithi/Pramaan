'use client';

import React from 'react';
import Link from 'next/link';
import { CheckCircle2, RotateCcw, ArrowRight } from 'lucide-react';
import { AuditFinding, FindingDecision } from '@/types/audit';

interface AuditSummaryCardProps {
  findings: AuditFinding[];
  decisions: Record<string, FindingDecision>;
  onRestart: () => void;
}

export function AuditSummaryCard({ findings, decisions, onRestart }: AuditSummaryCardProps) {
  const total = findings.length;
  const accepted = Object.values(decisions).filter((d) => d.decision === 'accept').length;
  const rejected = Object.values(decisions).filter((d) => d.decision === 'reject').length;
  const remaining = total - (accepted + rejected);

  return (
    <div
      id="card-audit-complete"
      className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-6 backdrop-blur-sm"
    >
      {/* Header */}
      <div className="flex items-center gap-3 border-b border-zinc-800/80 pb-5">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
          <CheckCircle2 size={18} />
        </span>
        <div>
          <h2 className="text-base font-semibold text-zinc-100">
            Audit Review Complete
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            All flagged security controls have been processed.
          </p>
        </div>
      </div>

      {/* Clean Metric Stats */}
      <div className="grid grid-cols-4 gap-3 my-5">
        <div className="rounded-lg border border-zinc-800/80 bg-zinc-950/60 p-3 text-center">
          <div className="text-[11px] font-mono text-zinc-500 uppercase">Total</div>
          <div className="text-lg font-bold font-mono text-zinc-200 mt-0.5">{total}</div>
        </div>

        <div className="rounded-lg border border-zinc-800/80 bg-zinc-950/60 p-3 text-center">
          <div className="text-[11px] font-mono text-emerald-400 uppercase">Accepted</div>
          <div className="text-lg font-bold font-mono text-emerald-400 mt-0.5">{accepted}</div>
        </div>

        <div className="rounded-lg border border-zinc-800/80 bg-zinc-950/60 p-3 text-center">
          <div className="text-[11px] font-mono text-rose-400 uppercase">Rejected</div>
          <div className="text-lg font-bold font-mono text-rose-400 mt-0.5">{rejected}</div>
        </div>

        <div className="rounded-lg border border-zinc-800/80 bg-zinc-950/60 p-3 text-center">
          <div className="text-[11px] font-mono text-zinc-500 uppercase">Remaining</div>
          <div className="text-lg font-bold font-mono text-zinc-400 mt-0.5">{remaining}</div>
        </div>
      </div>

      {/* Summary Note */}
      <div className="text-xs text-zinc-400 bg-zinc-950/40 rounded-lg p-3 border border-zinc-800/60 mb-6">
        <strong className="text-zinc-200">Result: </strong>
        {accepted} remediation{accepted !== 1 ? 's' : ''} approved and {rejected} exception{rejected !== 1 ? 's' : ''} logged.
      </div>
      
      {/* FINAL DECISION STATUS */}
      <div className={`mt-2 mb-6 rounded-lg border p-4 text-center ${
        rejected === 0 
          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400' 
          : 'border-rose-500/30 bg-rose-500/10 text-rose-400'
      }`}>
        <div className="text-[10px] uppercase tracking-widest font-bold mb-1 opacity-80">Final Audit Status</div>
        <div className="text-xl font-black tracking-tight">
          {rejected === 0 ? 'APPROVED' : 'INCOMPATIBLE'}
        </div>
      </div>

      {/* Action Buttons */}
      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={onRestart}
          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors"
        >
          <RotateCcw size={13} />
          <span>Restart</span>
        </button>

        <Link
          href="/"
          className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 px-4 py-1.5 text-xs font-semibold text-white transition-colors"
        >
          <span>Back to Dashboard</span>
          <ArrowRight size={13} />
        </Link>
      </div>
    </div>
  );
}
