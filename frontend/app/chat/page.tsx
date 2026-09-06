'use client';

import React, { useState, useEffect } from 'react';
import { AuditHeader } from '@/components/chat/AuditHeader';
import { FindingCard } from '@/components/chat/FindingCard';
import { AuditSummaryCard } from '@/components/chat/AuditSummaryCard';
import { MOCK_AUDIT_FINDINGS, MOCK_AUDIT_SESSION_ID } from '@/lib/mockAuditData';
import { AuditFinding, AuditStatus, DecisionType, FindingDecision } from '@/types/audit';
import { API_BASE } from '@/lib/api';
import { takePendingDisconnectNotice } from '@/lib/connections';

export default function AuditChatWorkflowPage() {
  // All findings from the backend (CONTRADICTION + UNVERIFIED mixed)
  const [findings, setFindings] = useState<AuditFinding[]>([]);
  const [complianceResult, setComplianceResult] = useState<any>(null);
  const [isGeneratingReport, setIsGeneratingReport] = useState(false);
  const [decisions, setDecisions] = useState<Record<string, FindingDecision>>({});
  const [currentIndex, setCurrentIndex] = useState<number>(0);
  const [processingFindingId, setProcessingFindingId] = useState<string | null>(null);

  // Workflow integration states
  const [device, setDevice] = useState<any>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isAnalyzed, setIsAnalyzed] = useState(false);
  const [normalizedData, setNormalizedData] = useState<any[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [collectionNotice, setCollectionNotice] = useState<string | null>(null);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);

  // A connection that had to be dropped so this device could be audited.
  const [pendingDisconnectNotice, setPendingDisconnectNotice] = useState<string | null>(null);
  const [disconnectPopup, setDisconnectPopup] = useState<string | null>(null);

  useEffect(() => {
    const stored = sessionStorage.getItem('selectedDevice');
    if (stored) {
      const selectedDevice = JSON.parse(stored);
      setDevice(selectedDevice);
      setPendingDisconnectNotice(takePendingDisconnectNotice(selectedDevice.device_id));
    }
  }, []);

  // Split findings into contradiction (has Accept/Reject) and unverified (read-only)
  const contradictionFindings = findings.filter(f => f.complianceStatus !== 'UNVERIFIED');
  const unverifiedFindings = findings.filter(f => f.complianceStatus === 'UNVERIFIED');
  const unverifiedCount = unverifiedFindings.length;

  // Audit is complete once all contradiction findings have been decided
  const isAuditComplete = currentIndex >= contradictionFindings.length;

  // Final audit status derived from compliance result or computed locally
  const auditStatus: AuditStatus =
    (complianceResult?.audit_status as AuditStatus) ||
    (Object.values(decisions).some(d => d.decision === 'reject')
      ? 'INCOMPATIBLE'
      : unverifiedCount > 0
      ? 'NEEDS_REVIEW'
      : 'APPROVED');

  const handleAnalyze = async () => {
    if (!device) return;
    setIsAnalyzing(true);
    setAnalyzeError(null);
    try {
      // 1. Collect actual configuration → stored in Redis.
      const collectRes = await fetch(`${API_BASE}/api/devices/${device.device_id}/collect-config`, {
        method: 'POST',
      });

      let sessionId: string | null = null;
      if (collectRes.ok) {
        const collectData = await collectRes.json();
        sessionId = collectData.session_id;
        setActiveSessionId(sessionId);
        setCollectionNotice(collectData.message ?? null);
      } else if (device.is_external) {
        const body = await collectRes.json().catch(() => null);
        throw new Error(body?.detail ?? 'Could not read the configuration from the external device.');
      }

      // 2. Normalize — Claude extracts settings, matches canonical controls, synthesizes UNVERIFIED.
      const res = await fetch(`${API_BASE}/api/audit/${device.device_id}/normalize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(
          sessionId
            ? { session_id: sessionId }
            : { actual_configuration: 'version 17.3\nline vty 0 15\n transport input telnet ssh' }
        ),
      });

      if (!res.ok) throw new Error('Failed to normalize configuration');
      const normalizeData = await res.json();
      setNormalizedData(normalizeData.normalized_configuration);

      // 3. Compliance evaluation — tristate PASS / CONTRADICTION / UNVERIFIED
      let mappedFindings: AuditFinding[] = [];
      let compResult = null;

      if (normalizeData.findings && normalizeData.findings.length > 0) {
        // Backend returned AuditFindingOutput-style findings (pattern-based).
        // These don't carry complianceStatus — treat them as CONTRADICTION.
        mappedFindings = normalizeData.findings.map((f: any) => ({
          ...f,
          complianceStatus: 'CONTRADICTION' as const,
        }));
        compResult = {
          total_controls: normalizeData.normalized_configuration.length,
          passed: normalizeData.normalized_configuration.filter((c: any) => c.found && c.status === 'matched').length,
          contradictions: normalizeData.findings.length,
          unverified: normalizeData.normalized_configuration.filter((c: any) => !c.found).length,
          audit_status: normalizeData.normalized_configuration.some((c: any) => !c.found)
            ? 'NEEDS_REVIEW'
            : 'APPROVED',
        };

        // Append UNVERIFIED controls synthesized during normalization
        const unverifiedControls = normalizeData.normalized_configuration.filter(
          (c: any) => !c.found
        );
        for (const ctrl of unverifiedControls) {
          mappedFindings.push({
            id: `UNV-${ctrl.canonical_name}`,
            canonical_name: ctrl.canonical_name,
            resourceName: device.device_id,
            resourceType: device.device_type || 'Router',
            vendor: device.vendor || 'Unknown',
            policyControl: 'N/A',
            standard: 'Security Baseline',
            title: ctrl.canonical_name,
            detectedIssue: `${ctrl.canonical_name} could not be verified from the collected configuration.`,
            severity: 'MEDIUM',
            riskScore: 0,
            evidenceSnippet: '',
            evidenceLanguage: 'text',
            aiExplanation: '',
            remediationAction: '',
            impactAssessment: '',
            complianceStatus: 'UNVERIFIED' as const,
            requiredValue: ctrl.required_value ?? null,
          });
        }
        if (unverifiedControls.length > 0) {
          compResult.audit_status = 'NEEDS_REVIEW';
        }
      } else {
        // Compliance engine path — returns proper tristate ComplianceResult
        const complianceRes = await fetch(`${API_BASE}/api/audit/${device.device_id}/compliance`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ normalized_configuration: normalizeData.normalized_configuration }),
        });

        if (!complianceRes.ok) throw new Error('Failed to evaluate compliance');

        compResult = await complianceRes.json();

        mappedFindings = compResult.findings.map((f: any) => {
          const isUnverified = f.status === 'UNVERIFIED';
          return {
            id: f.finding_id || f.id,
            canonical_name: f.canonical_name,
            resourceName: f.canonical_name || f.resourceName || device.device_id,
            resourceType: device.device_type || 'Router',
            vendor: device.vendor || 'Unknown',
            policyControl: f.control_id || 'Unknown',
            standard: 'Security Baseline',
            title: f.canonical_name || f.title || 'Unnamed control',
            detectedIssue: isUnverified
              ? `${f.canonical_name} could not be verified from the collected configuration.`
              : `Expected: ${
                  typeof f.required_value === 'object'
                    ? JSON.stringify(f.required_value)
                    : f.required_value
                }, Actual: ${f.actual_value}`,
            severity: f.severity,
            riskScore: isUnverified ? 0 : 80,
            evidenceSnippet: isUnverified ? '' : (f.evidence || f.evidenceSnippet || ''),
            evidenceLanguage: 'text',
            aiExplanation: f.description || '',
            remediationAction: isUnverified
              ? ''
              : `Configure setting to match required value. Comparison: ${f.comparison}`,
            impactAssessment: isUnverified ? '' : 'Non-compliance exposes system to security risks.',
            complianceStatus: f.status as 'CONTRADICTION' | 'UNVERIFIED',
            requiredValue: isUnverified ? f.required_value : undefined,
          };
        });
      }

      setComplianceResult(compResult);
      setFindings(mappedFindings);
      setIsAnalyzed(true);
    } catch (err) {
      console.error('Audit analysis failed:', err);
      setAnalyzeError(err instanceof Error ? err.message : 'Failed to analyze configuration.');
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleDecision = async (findingId: string, decision: DecisionType) => {
    if (processingFindingId) return;
    setProcessingFindingId(findingId);
    try {
      await new Promise((resolve) => setTimeout(resolve, 500));
      const now = new Date();
      const formattedTimestamp = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      const newDecision: FindingDecision = {
        findingId,
        decision,
        timestamp: formattedTimestamp,
        remediatedBy: 'Auditor',
        auditSessionId: activeSessionId || MOCK_AUDIT_SESSION_ID,
        status: 'COMPLETED',
      };
      setDecisions((prev) => ({ ...prev, [findingId]: newDecision }));
      setCurrentIndex((prev) => prev + 1);
    } catch (error) {
      console.error('Decision submission error:', error);
    } finally {
      setProcessingFindingId(null);
    }
  };

  useEffect(() => {
    if (currentIndex > 0 && isAnalyzed) {
      const timer = setTimeout(() => {
        if (isAuditComplete) {
          document.getElementById('card-audit-complete')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } else {
          const nextFinding = contradictionFindings[currentIndex];
          if (nextFinding) {
            document.getElementById(`card-${nextFinding.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
          }
        }
      }, 80);
      return () => clearTimeout(timer);
    }
  }, [currentIndex, isAuditComplete, contradictionFindings, isAnalyzed]);

  useEffect(() => {
    if (!pendingDisconnectNotice || !isAnalyzed || !isAuditComplete || contradictionFindings.length === 0) return;
    setDisconnectPopup(pendingDisconnectNotice);
    setPendingDisconnectNotice(null);
  }, [pendingDisconnectNotice, isAnalyzed, isAuditComplete, contradictionFindings.length]);

  const handleRestart = () => {
    setDecisions({});
    setCurrentIndex(0);
    setProcessingFindingId(null);
    setIsAnalyzed(false);
    setNormalizedData([]);
    setFindings([]);
    setComplianceResult(null);
    setCollectionNotice(null);
    setAnalyzeError(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleGenerateReport = async () => {
    if (!device || !complianceResult) return;
    // Extra guard — should not be reachable when unverifiedCount > 0 (button is hidden)
    if (unverifiedCount > 0) {
      alert(`Cannot generate report: ${unverifiedCount} control(s) are UNVERIFIED.`);
      return;
    }
    setIsGeneratingReport(true);
    try {
      const payload = {
        device_id: device.device_id,
        session_id: activeSessionId,
        total_controls: complianceResult.total_controls,
        passed: complianceResult.passed,
        contradictions: complianceResult.contradictions,
        unverified: unverifiedCount,
        audit_status: auditStatus,
        findings: findings,
        decisions: Object.fromEntries(
          Object.entries(decisions).map(([k, v]) => [k, v.decision])
        ),
      };

      const res = await fetch(`${API_BASE}/api/audit/${device.device_id}/report`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail ?? 'Failed to generate report');
      }

      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `compliance_report_${device.device_id}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error(err);
      alert(err instanceof Error ? err.message : 'Error generating report. See console.');
    } finally {
      setIsGeneratingReport(false);
    }
  };

  const completedCount = Object.keys(decisions).length;

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 antialiased">
      <AuditHeader completedCount={completedCount} totalCount={contradictionFindings.length} />

      <main className="mx-auto max-w-2xl px-4 py-8">
        <div className="space-y-4">

          {/* Analyze Configuration Stage */}
          {!isAnalyzed ? (
            <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-6">
              <h2 className="text-lg font-semibold text-zinc-100">Stage 2: Fetch &amp; Analyze Configuration</h2>
              <p className="mt-2 text-sm text-zinc-400">
                Collect raw configuration from {device ? `${device.vendor} (${device.device_id})` : 'the selected device'}, store temporarily in Redis, extract security settings via Claude, and match against canonical controls.
              </p>
              {device?.is_external && (
                <p className="mt-2 text-xs text-amber-400/90">
                  External device &mdash; the configuration is read live over SSH from the connected {device.model?.toLowerCase() ?? 'network device'}.
                </p>
              )}
              {analyzeError && (
                <p className="mt-3 rounded-lg border border-red-900/40 bg-red-950/30 px-3 py-2 text-xs text-red-300">{analyzeError}</p>
              )}
              <button
                onClick={handleAnalyze}
                disabled={isAnalyzing || !device}
                className="mt-4 rounded-lg bg-zinc-100 px-4 py-2 text-sm font-medium text-zinc-900 hover:bg-zinc-200 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                {isAnalyzing ? 'Collecting & Analyzing...' : 'Collect & Analyze Configuration'}
              </button>
            </div>
          ) : (
            <div className="rounded-xl border border-emerald-900/30 bg-emerald-950/20 p-6">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold text-emerald-400">Configuration Normalized</h2>
                {activeSessionId && (
                  <span className="font-mono text-xs text-zinc-500">Session: {activeSessionId}</span>
                )}
              </div>
              {collectionNotice && <p className="mt-2 text-xs text-zinc-500">{collectionNotice}</p>}
              <div className="mt-4 space-y-3">
                {normalizedData.map((ctrl, idx) => (
                  <div key={idx} className="rounded-lg border border-zinc-800 bg-zinc-900/80 p-3 text-sm">
                    <div className="flex justify-between items-center mb-2">
                      <span className="font-mono text-zinc-300 font-medium">{ctrl.canonical_name}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${
                        ctrl.status === 'matched'
                          ? 'bg-emerald-500/10 text-emerald-400'
                          : ctrl.status === 'unverified'
                          ? 'bg-amber-500/10 text-amber-400'
                          : 'bg-blue-500/10 text-blue-400'
                      }`}>
                        {ctrl.status === 'matched'
                          ? 'Matched'
                          : ctrl.status === 'unverified'
                          ? '⚠ Unverified'
                          : 'New Persisted'}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-zinc-500 mt-2">
                      <div><span className="text-zinc-400">Value:</span> {ctrl.actual_value !== null && ctrl.actual_value !== undefined ? String(ctrl.actual_value) : '—'}</div>
                      <div><span className="text-zinc-400">Confidence:</span> {ctrl.match_confidence ? (ctrl.match_confidence * 100).toFixed(0) + '%' : 'N/A'}</div>
                      <div className="col-span-2 truncate"><span className="text-zinc-400">Source:</span> {ctrl.source_field || '—'}</div>
                      <div className="col-span-2 text-xs"><span className="text-zinc-400">Meaning:</span> {ctrl.security_meaning || '—'}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Compliance Summary banner */}
          {isAnalyzed && complianceResult && (
            <div className="rounded-xl border border-blue-900/30 bg-blue-950/20 p-6 text-sm">
              <h2 className="text-base font-semibold text-blue-400 mb-2">Compliance Evaluation</h2>
              {complianceResult.contradictions === 0 && complianceResult.unverified === 0 ? (
                <div className="text-emerald-400 font-bold">✅ All required security controls satisfied!</div>
              ) : (
                <div className="space-y-1 text-blue-300">
                  <div>
                    Evaluated {complianceResult.total_controls} controls &mdash;{' '}
                    <span className="text-emerald-400">{complianceResult.passed} passed</span>,{' '}
                    <span className="text-rose-400">{complianceResult.contradictions} contradiction{complianceResult.contradictions !== 1 ? 's' : ''}</span>,{' '}
                    <span className="text-amber-400">{complianceResult.unverified ?? unverifiedCount} unverified</span>.
                  </div>
                </div>
              )}
            </div>
          )}

          {/* CONTRADICTION findings — one-by-one Accept/Reject workflow */}
          {isAnalyzed && contradictionFindings.map((finding, idx) => {
            if (idx > currentIndex) return null;

            const isActive = idx === currentIndex && !decisions[finding.id];
            const isProcessing = processingFindingId === finding.id;
            const decision = decisions[finding.id];

            return (
              <FindingCard
                key={finding.id}
                finding={finding}
                index={idx}
                totalFindings={contradictionFindings.length}
                isActive={isActive}
                isProcessing={isProcessing}
                decision={decision}
                onDecision={handleDecision}
              />
            );
          })}

          {/* UNVERIFIED findings — shown after contradictions are resolved, read-only */}
          {isAnalyzed && isAuditComplete && unverifiedFindings.length > 0 && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 py-2">
                <div className="h-px flex-1 bg-amber-900/30" />
                <span className="text-xs font-mono text-amber-400 uppercase tracking-wider">
                  ⚠ Unverified Controls ({unverifiedFindings.length})
                </span>
                <div className="h-px flex-1 bg-amber-900/30" />
              </div>
              {unverifiedFindings.map((finding) => (
                <FindingCard
                  key={finding.id}
                  finding={finding}
                  index={0}
                  totalFindings={0}
                  isActive={false}
                  isProcessing={false}
                  onDecision={() => {}}
                />
              ))}
            </div>
          )}

          {/* Final summary card — shown once all contradiction findings are decided */}
          {isAnalyzed && isAuditComplete && (
            <AuditSummaryCard
              findings={findings}
              decisions={decisions}
              unverifiedCount={unverifiedCount}
              auditStatus={auditStatus}
              onRestart={handleRestart}
              onGenerateReport={handleGenerateReport}
              isGeneratingReport={isGeneratingReport}
            />
          )}
        </div>
      </main>

      {disconnectPopup && (
        <div
          className="fixed inset-0 z-50 grid place-items-center bg-zinc-950/70 p-4 backdrop-blur-sm"
          role="alertdialog"
          aria-modal="true"
          aria-label={disconnectPopup}
          data-testid="popup-connection-disconnected"
        >
          <div className="w-full max-w-sm rounded-xl border border-amber-900/40 bg-zinc-900 p-6 shadow-2xl">
            <h3 className="text-base font-semibold text-amber-400">{disconnectPopup}</h3>
            <p className="mt-2 text-xs text-zinc-400">
              The conflicting connection was dropped so the apply/reject decisions for {device?.vendor} {device?.device_type ?? 'device'} could be completed.
            </p>
            <button
              onClick={() => setDisconnectPopup(null)}
              className="mt-5 w-full rounded-lg bg-zinc-100 px-4 py-2 text-sm font-medium text-zinc-900 transition-colors hover:bg-zinc-200"
              data-testid="button-dismiss-disconnected"
            >
              OK
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
