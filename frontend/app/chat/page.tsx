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

  // Final audit status derived from decisions priority: REJECTED > UNVERIFIED > APPROVED
  const auditStatus: AuditStatus =
    Object.values(decisions).some((d: any) => d?.decision === 'reject')
      ? 'INCOMPATIBLE'
      : unverifiedCount > 0
      ? 'NEEDS_REVIEW'
      : 'APPROVED';

  const handleAnalyze = async () => {
    if (!device) return;
    setIsAnalyzing(true);
    setAnalyzeError(null);

    // ── Audit Runtime Diagnostics Log ──
    console.log('[PRAMAAN-AUDIT] ===== AUDIT START =====');
    console.log(`[PRAMAAN-AUDIT] Device: ${device.model || device.hostname || device.device_id}`);
    console.log(`[PRAMAAN-AUDIT] Device ID: ${device.device_id}`);
    console.log(`[PRAMAAN-AUDIT] Vendor: ${device.vendor || 'N/A'}`);
    console.log(`[PRAMAAN-AUDIT] Device Type: ${device.device_type || 'N/A'}`);
    console.log('[PRAMAAN-AUDIT] REQUIRED CONFIGURATION:');
    console.log('[PRAMAAN-AUDIT]', JSON.stringify(device.required_configuration || {}, null, 2));

    try {
      // 1. Collect actual configuration → stored in Redis under session_id
      console.log('[PRAMAAN-AUDIT] COLLECTION START');
      const collectRes = await fetch(`${API_BASE}/api/devices/${device.device_id}/collect-config`, {
        method: 'POST',
      });

      if (!collectRes.ok) {
        const body = await collectRes.json().catch(() => null);
        throw new Error(body?.detail ?? `Could not collect configuration for device '${device.device_id}'.`);
      }

      const collectData = await collectRes.json();
      const sessionId = collectData.session_id;
      setActiveSessionId(sessionId);
      setCollectionNotice(collectData.message ?? null);

      console.log('[PRAMAAN-AUDIT] COLLECTION RESULT:', collectData);
      console.log(`[PRAMAAN-AUDIT] RAW SYSTEM CONFIGURATION: Session ${sessionId} (${collectData.config_size_bytes || 0} bytes)`);

      // 2. Normalize configuration using the session_id from collection
      console.log('[PRAMAAN-AUDIT] NORMALIZATION START');
      const res = await fetch(`${API_BASE}/api/audit/${device.device_id}/normalize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId }),
      });

      if (!res.ok) throw new Error('Failed to normalize configuration');
      const normalizeData = await res.json();
      setNormalizedData(normalizeData.normalized_configuration);

      // ── System Collector Runtime Diagnostic Log ──
      console.log('[PRAMAAN-SYSTEM] ===== APPLICATION HOST COLLECTION =====');
      console.log(`[PRAMAAN-SYSTEM] Hostname: ${collectData.metadata?.hostname || 'Application Host'}`);
      console.log(`[PRAMAAN-SYSTEM] OS: ${collectData.metadata?.os_family || 'Host OS'}`);
      console.log(`[PRAMAAN-SYSTEM] OS Version: ${collectData.metadata?.evidence_schema || 'Local System Collector'}`);
      console.log(`[PRAMAAN-SYSTEM] Collection successful: true`);
      console.log('[PRAMAAN-SYSTEM] Raw collected system configuration:');
      console.log(collectData);
      console.log('[PRAMAAN-SYSTEM] Extracted system fields:');
      console.log(normalizeData.normalized_configuration);
      console.log('[PRAMAAN-SYSTEM] ===== END SYSTEM COLLECTION =====');

      console.log('[PRAMAAN-AUDIT] EXTRACTED FIELDS:');
      console.log('[PRAMAAN-AUDIT]', normalizeData.normalized_configuration);

      console.log('[PRAMAAN-AUDIT] NORMALIZED CONTROLS:');
      normalizeData.normalized_configuration?.forEach((ctrl: any) => {
        console.log(`[PRAMAAN-AUDIT] Control: ${ctrl.canonical_name} | Found: ${ctrl.found} | Actual: ${ctrl.actual_value} | SourceField: ${ctrl.source_field}`);
      });

      // 3. Compliance evaluation — tristate PASS / CONTRADICTION / UNVERIFIED
      const complianceRes = await fetch(`${API_BASE}/api/audit/${device.device_id}/compliance`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ normalized_configuration: normalizeData.normalized_configuration }),
      });

      if (!complianceRes.ok) throw new Error('Failed to evaluate compliance');

      const compResult = await complianceRes.json();

      // Log Compliance Input
      console.log('[PRAMAAN-AUDIT] COMPLIANCE INPUT:');
      const reqConfig = device.required_configuration || {};
      const normConfig: any[] = normalizeData.normalized_configuration || [];

      Object.entries(reqConfig).forEach(([ctrlName, reqVal]) => {
        const normItem = normConfig.find(
          (n: any) => n.canonical_name === ctrlName || n.canonical_name?.toUpperCase() === ctrlName.toUpperCase()
        );
        const actVal = normItem && normItem.found ? normItem.actual_value : 'NOT_FOUND';
        console.log(`[PRAMAAN-AUDIT] ${ctrlName} | REQUIRED=${JSON.stringify(reqVal)} | ACTUAL=${JSON.stringify(actVal)}`);
      });

      // Log Final Result
      console.log('[PRAMAAN-AUDIT] FINAL RESULT:');
      Object.entries(reqConfig).forEach(([ctrlName, reqVal]) => {
        const finding = compResult.findings?.find(
          (f: any) => f.canonical_name === ctrlName || f.canonical_name?.toUpperCase() === ctrlName.toUpperCase()
        );
        const status = finding ? finding.status : 'PASSED';
        const normItem = normConfig.find(
          (n: any) => n.canonical_name === ctrlName || n.canonical_name?.toUpperCase() === ctrlName.toUpperCase()
        );
        const actVal = finding ? finding.actual_value : (normItem ? normItem.actual_value : null);
        console.log(`[PRAMAAN-AUDIT] ${ctrlName} | STATUS=${status} | REQUIRED=${JSON.stringify(reqVal)} | ACTUAL=${JSON.stringify(actVal)}`);
      });

      // Log UNVERIFIED diagnostics
      const unverifiedFindings = compResult.findings?.filter((f: any) => f.status === 'UNVERIFIED') || [];
      if (unverifiedFindings.length > 0) {
        unverifiedFindings.forEach((f: any) => {
          const ctrlName = f.canonical_name;
          const reqVal = f.required_value;
          const normItem = normConfig.find(
            (n: any) => n.canonical_name === ctrlName || n.canonical_name?.toUpperCase() === ctrlName.toUpperCase()
          );

          let reason = '';
          if (!normItem) {
            reason = 'The application-host collector did not collect the setting (no matched or normalized control found).';
          } else if (!normItem.found || normItem.actual_value === null) {
            if (normItem.source_field) {
              reason = `Extraction identified field ('${normItem.source_field}') but normalization failed to produce a valid actual value.`;
            } else {
              reason = 'Collector ran but extraction did not identify setting or dictionary matching failed to map to this control.';
            }
          } else {
            reason = 'The actual value was lost before compliance evaluation.';
          }

          console.log('[PRAMAAN-AUDIT] UNVERIFIED:');
          console.log(`[PRAMAAN-AUDIT] Control: ${ctrlName}`);
          console.log(`[PRAMAAN-AUDIT] Required: ${JSON.stringify(reqVal)}`);
          console.log(`[PRAMAAN-AUDIT] Actual: ${JSON.stringify(normItem?.actual_value ?? null)}`);
          console.log(`[PRAMAAN-AUDIT] Reason: ${reason}`);
        });
      }

      console.log('[PRAMAAN-AUDIT] ===== AUDIT END =====');

      const mappedFindings: AuditFinding[] = compResult.findings.map((f: any) => {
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

      setComplianceResult(compResult);
      setFindings(mappedFindings);
      setIsAnalyzed(true);
    } catch (err) {
      console.log('[PRAMAAN-SYSTEM] COLLECTION FAILED');
      console.log('[PRAMAAN-SYSTEM] Error:', err instanceof Error ? err.message : String(err));
      console.error('[PRAMAAN-AUDIT] Audit analysis failed:', err);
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
          Object.entries(decisions).map(([k, v]: [string, any]) => [k, v?.decision])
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
                <h2 className="text-lg font-semibold text-emerald-400">Compliance Results</h2>
                {activeSessionId && (
                  <span className="font-mono text-xs text-zinc-500">Session: {activeSessionId}</span>
                )}
              </div>
              {collectionNotice && <p className="mt-2 text-xs text-zinc-500">{collectionNotice}</p>}
              <div className="mt-4 space-y-3">
                {normalizedData
                  .filter((ctrl) => {
                    const CANONICAL_ALIASES: Record<string, string> = {
                      ADMIN_IDLE_TIMEOUT_MINUTES: 'ADMIN_IDLE_TIMEOUT',
                      ADMIN_IDLE_TIMEOUT_MINS: 'ADMIN_IDLE_TIMEOUT',
                      ADMIN_SESSION_TIMEOUT: 'ADMIN_IDLE_TIMEOUT',
                      IDLE_TIMEOUT_MINUTES: 'ADMIN_IDLE_TIMEOUT',
                      MIN_PASSWORD_LENGTH: 'PASSWORD_MIN_LENGTH',
                      PASSWORD_MINIMUM_LENGTH: 'PASSWORD_MIN_LENGTH',
                      PASSWORD_COMPLEXITY_ENABLED: 'STRONG_PASSWORD_POLICY',
                      STRONG_PASSWORD_POLICY_ENABLED: 'STRONG_PASSWORD_POLICY',
                      REMOTE_LOGGING_ENABLED: 'REMOTE_SYSLOG_ENABLED',
                      SYSLOG_REMOTE_ENABLED: 'REMOTE_SYSLOG_ENABLED',
                      PERMIT_ROOT_LOGIN: 'ROOT_LOGIN_VIA_SSH',
                      ROOT_SSH_LOGIN: 'ROOT_LOGIN_VIA_SSH',
                      ROOT_SSH_LOGIN_ENABLED: 'ROOT_LOGIN_VIA_SSH',
                      AUTO_UPDATE_ENABLED: 'FIRMWARE_AUTO_UPDATE_ENABLED',
                      PATCH_AUTO_UPDATE_ENABLED: 'FIRMWARE_AUTO_UPDATE_ENABLED',
                      CONFIG_CHANGE_LOGGING: 'CONFIGURATION_CHANGE_LOGGING',
                    };

                    const resolveCanonicalName = (name: string) => {
                      if (!name) return '';
                      const key = name.trim().toUpperCase().replace(/[^A-Z0-9]+/g, '_').replace(/^_+|_+$/g, '');
                      return CANONICAL_ALIASES[key] || key;
                    };

                    let finding: any = null;
                    if (complianceResult && complianceResult.findings) {
                      finding = complianceResult.findings.find((f: any) => {
                        const fNorm = resolveCanonicalName(f.canonical_name);
                        const cNorm = resolveCanonicalName(ctrl.canonical_name);
                        return fNorm === cNorm;
                      });
                    }

                    const cNorm = resolveCanonicalName(ctrl.canonical_name);
                    let devReq: any = undefined;
                    if (device?.required_configuration) {
                      for (const [rk, rv] of Object.entries(device.required_configuration)) {
                        if (resolveCanonicalName(rk) === cNorm) {
                          devReq = rv;
                          break;
                        }
                      }
                    }

                    const reqVal = finding ? finding.required_value : (ctrl.required_value ?? devReq);
                    
                    if (reqVal === null || reqVal === undefined) return false;
                    if (typeof reqVal === 'object' && reqVal !== null && 'value' in reqVal) {
                      const innerVal = reqVal.value;
                      if (innerVal === null || innerVal === undefined) return false;
                    }
                    if (typeof reqVal === 'string') {
                      const s = reqVal.trim().toLowerCase();
                      if (['', '-', 'null', 'none', 'n/a', 'undefined'].includes(s)) return false;
                    }
                    return true;
                  })
                  .map((ctrl, idx) => {
                  let uiStatus = 'PASSED';
                  let uiColorClass = 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20';

                  const CANONICAL_ALIASES: Record<string, string> = {
                    ADMIN_IDLE_TIMEOUT_MINUTES: 'ADMIN_IDLE_TIMEOUT',
                    ADMIN_IDLE_TIMEOUT_MINS: 'ADMIN_IDLE_TIMEOUT',
                    ADMIN_SESSION_TIMEOUT: 'ADMIN_IDLE_TIMEOUT',
                    IDLE_TIMEOUT_MINUTES: 'ADMIN_IDLE_TIMEOUT',
                    MIN_PASSWORD_LENGTH: 'PASSWORD_MIN_LENGTH',
                    PASSWORD_MINIMUM_LENGTH: 'PASSWORD_MIN_LENGTH',
                    PASSWORD_COMPLEXITY_ENABLED: 'STRONG_PASSWORD_POLICY',
                    STRONG_PASSWORD_POLICY_ENABLED: 'STRONG_PASSWORD_POLICY',
                    REMOTE_LOGGING_ENABLED: 'REMOTE_SYSLOG_ENABLED',
                    SYSLOG_REMOTE_ENABLED: 'REMOTE_SYSLOG_ENABLED',
                    PERMIT_ROOT_LOGIN: 'ROOT_LOGIN_VIA_SSH',
                    ROOT_SSH_LOGIN: 'ROOT_LOGIN_VIA_SSH',
                    ROOT_SSH_LOGIN_ENABLED: 'ROOT_LOGIN_VIA_SSH',
                    AUTO_UPDATE_ENABLED: 'FIRMWARE_AUTO_UPDATE_ENABLED',
                    PATCH_AUTO_UPDATE_ENABLED: 'FIRMWARE_AUTO_UPDATE_ENABLED',
                    CONFIG_CHANGE_LOGGING: 'CONFIGURATION_CHANGE_LOGGING',
                  };

                  const resolveCanonicalName = (name: string) => {
                    if (!name) return '';
                    const key = name.trim().toUpperCase().replace(/[^A-Z0-9]+/g, '_').replace(/^_+|_+$/g, '');
                    return CANONICAL_ALIASES[key] || key;
                  };

                  let finding: any = null;

                  if (complianceResult && complianceResult.findings) {
                    finding = complianceResult.findings.find((f: any) => {
                      const fNorm = resolveCanonicalName(f.canonical_name);
                      const cNorm = resolveCanonicalName(ctrl.canonical_name);
                      return fNorm === cNorm;
                    });
                    
                    if (finding) {
                      if (finding.status === 'CONTRADICTION') {
                        uiStatus = 'CONTRADICTION';
                        uiColorClass = 'bg-rose-500/10 text-rose-400 border border-rose-500/20';
                      } else if (finding.status === 'UNVERIFIED') {
                        uiStatus = 'UNVERIFIED';
                        uiColorClass = 'bg-amber-500/10 text-amber-400 border border-amber-500/20';
                      } else if (finding.status === 'PASS') {
                        uiStatus = 'PASSED';
                        uiColorClass = 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20';
                      }
                    } else if (ctrl.status === 'unverified' || !ctrl.found) {
                      uiStatus = 'UNVERIFIED';
                      uiColorClass = 'bg-amber-500/10 text-amber-400 border border-amber-500/20';
                    }
                  } else {
                    if (ctrl.status === 'unverified' || !ctrl.found) {
                      uiStatus = 'UNVERIFIED';
                      uiColorClass = 'bg-amber-500/10 text-amber-400 border border-amber-500/20';
                    }
                  }

                  // Determine Required Value
                  let reqVal = finding ? finding.required_value : ctrl.required_value;
                  const formatVal = (val: any) => {
                    if (val === null || val === undefined) return '—';
                    if (typeof val === 'boolean') return String(val);
                    if (typeof val === 'object') {
                      if (val.value !== undefined) return String(val.value);
                      return JSON.stringify(val);
                    }
                    return String(val);
                  };

                  const formattedRequired = formatVal(reqVal);

                  // Determine Actual Value
                  let actVal = finding ? finding.actual_value : ctrl.actual_value;
                  const isNotFound = uiStatus === 'UNVERIFIED' || actVal === null || actVal === undefined || ctrl.found === false;
                  const formattedActual = isNotFound ? 'Not Found' : formatVal(actVal);

                  return (
                    <div key={idx} className="rounded-lg border border-zinc-800 bg-zinc-900/80 p-3.5 text-sm">
                      <div className="flex justify-between items-center mb-2.5">
                        <span className="font-mono text-zinc-200 font-semibold">{ctrl.canonical_name}</span>
                        <span className={`px-2.5 py-0.5 rounded text-xs font-medium ${uiColorClass}`}>
                          {uiStatus === 'UNVERIFIED' ? '⚠ UNVERIFIED' : uiStatus}
                        </span>
                      </div>
                      <div className="grid grid-cols-2 gap-3 text-xs mt-2 font-mono">
                        <div>
                          <span className="text-zinc-500 font-sans">Required:</span>{' '}
                          <span className="text-zinc-200">{formattedRequired}</span>
                        </div>
                        <div>
                          <span className="text-zinc-500 font-sans">Actual:</span>{' '}
                          <span className={isNotFound ? 'text-amber-400/90 italic font-sans' : 'text-zinc-200'}>
                            {formattedActual}
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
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
              passedCount={complianceResult?.passed ?? 0}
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
