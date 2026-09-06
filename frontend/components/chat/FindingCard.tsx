'use client';

import React from 'react';
import { Check, X, Loader2, AlertTriangle } from 'lucide-react';
import { AuditFinding, DecisionType, FindingDecision } from '@/types/audit';

interface FindingCardProps {
  finding: AuditFinding;
  index: number;
  totalFindings: number;
  isActive: boolean;
  isProcessing: boolean;
  decision?: FindingDecision;
  onDecision: (findingId: string, decision: DecisionType) => void;
}

export function FindingCard({
  finding,
  index,
  totalFindings,
  isActive,
  isProcessing,
  decision,
  onDecision,
}: FindingCardProps) {
  const isCompleted = !!decision;
  const isAccepted = decision?.decision === 'accept';
  const isUnverified = finding.complianceStatus === 'UNVERIFIED';

  /* =========================================================================
     UNVERIFIED — read-only amber card, no Accept/Reject buttons
     ========================================================================= */
  if (isUnverified) {
    return (
      <div
        id={`card-${finding.id}`}
        className="rounded-xl border border-amber-900/40 bg-amber-950/20 p-5 shadow-md"
      >
        {/* Header */}
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <AlertTriangle size={15} className="text-amber-400 shrink-0" />
            <span className="text-xs font-mono font-bold text-amber-400 uppercase tracking-wider">
              Unverified
            </span>
          </div>
          <span className="px-2 py-0.5 rounded text-[11px] font-mono font-semibold bg-amber-500/10 text-amber-400">
            {finding.severity}
          </span>
        </div>

        {/* Control name */}
        <h3 className="text-sm font-semibold text-zinc-100 mb-1">
          {finding.canonical_name || finding.title}
        </h3>

        {/* Required vs detected */}
        <div className="grid grid-cols-2 gap-2 mt-3 text-xs">
          <div className="rounded-lg bg-zinc-900/60 border border-zinc-800 p-2">
            <div className="text-[10px] text-zinc-500 uppercase font-semibold mb-0.5">Required</div>
            <div className="text-zinc-300 font-mono">
              {finding.requiredValue !== undefined && finding.requiredValue !== null
                ? String(finding.requiredValue)
                : 'See policy'}
            </div>
          </div>
          <div className="rounded-lg bg-zinc-900/60 border border-zinc-800 p-2">
            <div className="text-[10px] text-zinc-500 uppercase font-semibold mb-0.5">Detected</div>
            <div className="text-amber-400/80 font-mono italic">Not found</div>
          </div>
        </div>

        {/* Explanation */}
        <p className="mt-3 text-xs text-zinc-400">
          The system could not verify this control from the collected configuration.
          Manual review is required before this device can be approved.
        </p>
      </div>
    );
  }

  /* =========================================================================
     COMPACT 1-LINE HISTORY FOR COMPLETED ITEMS
     ========================================================================= */
  if (isCompleted) {
    return (
      <div
        id={`card-${finding.id}`}
        className="flex items-center justify-between py-2 px-3 rounded border border-zinc-800/60 bg-zinc-900/30 text-xs font-mono"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <span
            className={
              isAccepted ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'
            }
          >
            {isAccepted ? '✓' : '✕'}
          </span>
          <span className="font-semibold text-zinc-200">{finding.resourceName}</span>
          <span className="text-zinc-600">—</span>
          <span className="text-zinc-400 truncate">{finding.title}</span>
        </div>

        <span
          className={`px-1.5 py-0.5 rounded text-[11px] font-semibold ${
            isAccepted
              ? 'text-emerald-400 bg-emerald-500/10'
              : 'text-rose-400 bg-rose-500/10'
          }`}
        >
          {isAccepted ? 'Accepted' : 'Rejected'}
        </span>
      </div>
    );
  }

  /* =========================================================================
     ACTIVE FOCUSED DECISION CARD — CONTRADICTION
     Only the critical information: Device, Issue, Evidence, Proposed Fix, Actions
     ========================================================================= */
  return (
    <div
      id={`card-${finding.id}`}
      className="rounded-xl border border-zinc-800 bg-zinc-900/80 p-6 shadow-xl relative"
    >
      {/* Finding Progress Tag */}
      <div className="absolute -top-3 left-6 rounded-md bg-zinc-800 px-2 py-0.5 text-[10px] font-mono font-bold text-zinc-300 border border-zinc-700">
        Finding {index + 1} of {totalFindings}
      </div>

      {/* Device & Severity */}
      <div className="flex items-center justify-between mb-4 mt-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-sm font-bold text-zinc-100">
            {finding.resourceName}
          </span>
          <span className="text-zinc-500 text-xs font-mono">({finding.vendor})</span>
        </div>

        <span
          className={`px-2 py-0.5 rounded text-xs font-mono font-bold ${
            finding.severity === 'CRITICAL'
              ? 'text-rose-400 bg-rose-500/10'
              : finding.severity === 'HIGH'
              ? 'text-orange-400 bg-orange-500/10'
              : 'text-amber-400 bg-amber-500/10'
          }`}
        >
          {finding.severity}
        </span>
      </div>

      {/* Detected Issue */}
      <div className="mb-4">
        <h3 className="text-base font-semibold text-zinc-100">
          {finding.title}
        </h3>
        <p className="mt-1 text-xs sm:text-sm text-zinc-300">
          {finding.detectedIssue}
        </p>
      </div>

      {/* Code Evidence */}
      <div className="mb-4 rounded-lg bg-zinc-950 p-3.5 border border-zinc-800 font-mono text-xs overflow-x-auto text-zinc-300">
        <div className="text-[10px] text-zinc-500 uppercase tracking-wider mb-1.5 font-semibold">
          Detected Configuration
        </div>
        <pre className="text-rose-300/90 whitespace-pre">
          <code>{finding.evidenceSnippet}</code>
        </pre>
      </div>

      {/* Proposed Remediation */}
      <div className="mb-6 rounded-lg bg-emerald-950/20 border border-emerald-900/30 p-3 text-xs">
        <div className="text-[10px] font-mono text-emerald-400 uppercase font-semibold mb-1">
          Proposed Remediation
        </div>
        <div className="text-zinc-200">
          {finding.remediationAction}
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center justify-end gap-3 pt-2 border-t border-zinc-800/80">
        {isProcessing ? (
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-400 py-1">
            <Loader2 size={14} className="animate-spin text-emerald-400" />
            <span>Applying decision...</span>
          </div>
        ) : (
          <>
            <button
              type="button"
              onClick={() => onDecision(finding.id, 'reject')}
              className="rounded-lg border border-zinc-700 bg-zinc-900 px-4 py-2 text-xs font-medium text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors"
            >
              Reject
            </button>
            <button
              type="button"
              onClick={() => onDecision(finding.id, 'accept')}
              className="rounded-lg bg-emerald-600 hover:bg-emerald-500 px-5 py-2 text-xs font-semibold text-white transition-colors shadow-sm"
            >
              Accept Remediation
            </button>
          </>
        )}
      </div>
    </div>
  );
}
