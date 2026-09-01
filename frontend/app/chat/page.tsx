'use client';

import React, { useState, useEffect } from 'react';
import { AuditHeader } from '@/components/chat/AuditHeader';
import { FindingCard } from '@/components/chat/FindingCard';
import { AuditSummaryCard } from '@/components/chat/AuditSummaryCard';
import { MOCK_AUDIT_FINDINGS, MOCK_AUDIT_SESSION_ID } from '@/lib/mockAuditData';
import { AuditFinding, DecisionType, FindingDecision } from '@/types/audit';

export default function AuditChatWorkflowPage() {
  const [findings, setFindings] = useState<AuditFinding[]>([]);
  const [complianceResult, setComplianceResult] = useState<any>(null);
  const [decisions, setDecisions] = useState<Record<string, FindingDecision>>({});
  const [currentIndex, setCurrentIndex] = useState<number>(0);
  const [processingFindingId, setProcessingFindingId] = useState<string | null>(null);

  // New states for Stage 2
  const [device, setDevice] = useState<any>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isAnalyzed, setIsAnalyzed] = useState(false);
  const [normalizedData, setNormalizedData] = useState<any[]>([]);

  useEffect(() => {
    const stored = sessionStorage.getItem('selectedDevice');
    if (stored) {
      setDevice(JSON.parse(stored));
    }
  }, []);

  const isAuditComplete = currentIndex >= findings.length;

  const handleAnalyze = async () => {
    if (!device) return;
    setIsAnalyzing(true);
    try {
      // Dummy configuration payload
      const dummyConfig = {
        "ssh": { "enabled": true, "version": 2 },
        "telnet": { "enabled": true },
        "password": { "minimum_length": 8 },
        "logging": { "enabled": true }
      };

      const res = await fetch(`http://127.0.0.1:8000/api/audit/${device.device_id}/normalize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ actual_configuration: JSON.stringify(dummyConfig) })
      });
      
      if (!res.ok) throw new Error("Failed to normalize configuration");
      
      const normalizeData = await res.json();
      setNormalizedData(normalizeData.normalized_configuration);

      // Stage 3: Call compliance engine
      const complianceRes = await fetch(`http://127.0.0.1:8000/api/audit/${device.device_id}/compliance`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ normalized_configuration: normalizeData.normalized_configuration })
      });
      
      if (!complianceRes.ok) throw new Error("Failed to evaluate compliance");
      
      const complianceData = await complianceRes.json();
      setComplianceResult(complianceData);

      // Map compliance findings to the existing UI's AuditFinding format
      const mappedFindings: AuditFinding[] = complianceData.findings.map((f: any) => ({
        id: f.finding_id,
        resourceName: f.canonical_name,
        resourceType: 'Router',
        vendor: device.vendor || 'Unknown',
        policyControl: f.control_id || 'Unknown',
        standard: 'Security Baseline',
        title: f.canonical_name,
        detectedIssue: `Expected: ${typeof f.required_value === 'object' ? JSON.stringify(f.required_value) : f.required_value}, Actual: ${f.actual_value}`,
        severity: f.severity,
        riskScore: 80,
        evidenceSnippet: f.evidence,
        evidenceLanguage: 'text',
        aiExplanation: f.description,
        remediationAction: `Configure setting to match required value. Comparison: ${f.comparison}`,
        impactAssessment: 'Non-compliance exposes system to security risks.'
      }));

      setFindings(mappedFindings);
      setIsAnalyzed(true);
    } catch (err) {
      console.error(err);
      alert("Failed to analyze configuration. See console for details.");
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
        auditSessionId: MOCK_AUDIT_SESSION_ID,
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
          const nextFinding = findings[currentIndex];
          if (nextFinding) {
            document.getElementById(`card-${nextFinding.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
          }
        }
      }, 80);
      return () => clearTimeout(timer);
    }
  }, [currentIndex, isAuditComplete, findings, isAnalyzed]);

  const handleRestart = () => {
    setDecisions({});
    setCurrentIndex(0);
    setProcessingFindingId(null);
    setIsAnalyzed(false);
    setNormalizedData([]);
    setFindings([]);
    setComplianceResult(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const completedCount = Object.keys(decisions).length;

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 antialiased">
      <AuditHeader completedCount={completedCount} totalCount={findings.length} />

      <main className="mx-auto max-w-2xl px-4 py-8">
        <div className="space-y-4">
          
          {/* Analyze Configuration Stage */}
          {!isAnalyzed ? (
            <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-6">
              <h2 className="text-lg font-semibold text-zinc-100">Stage 2: Analyze Configuration</h2>
              <p className="mt-2 text-sm text-zinc-400">
                Extract security settings from {device ? `${device.vendor} ${device.model}` : 'the selected device'} and match against the canonical dictionary.
              </p>
              <button
                onClick={handleAnalyze}
                disabled={isAnalyzing || !device}
                className="mt-4 rounded-lg bg-zinc-100 px-4 py-2 text-sm font-medium text-zinc-900 hover:bg-zinc-200 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                {isAnalyzing ? 'Analyzing...' : 'Analyze Configuration'}
              </button>
            </div>
          ) : (
            <div className="rounded-xl border border-emerald-900/30 bg-emerald-950/20 p-6">
              <h2 className="text-lg font-semibold text-emerald-400">Configuration Normalized</h2>
              <div className="mt-4 space-y-3">
                {normalizedData.map((ctrl, idx) => (
                  <div key={idx} className="rounded-lg border border-zinc-800 bg-zinc-900/80 p-3 text-sm">
                    <div className="flex justify-between items-center mb-2">
                      <span className="font-mono text-zinc-300 font-medium">{ctrl.canonical_name}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${ctrl.status === 'matched' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-amber-500/10 text-amber-400'}`}>
                        {ctrl.status === 'matched' ? 'Matched' : 'New Proposed'}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-zinc-500 mt-2">
                      <div><span className="text-zinc-400">Value:</span> {String(ctrl.actual_value)}</div>
                      <div><span className="text-zinc-400">Confidence:</span> {ctrl.match_confidence ? (ctrl.match_confidence * 100).toFixed(0) + '%' : 'N/A'}</div>
                      <div className="col-span-2 truncate"><span className="text-zinc-400">Source:</span> {ctrl.source_field}</div>
                      <div className="col-span-2 text-xs"><span className="text-zinc-400">Meaning:</span> {ctrl.security_meaning}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Compliance Summary if Analyzed */}
          {isAnalyzed && complianceResult && (
            <div className="rounded-xl border border-blue-900/30 bg-blue-950/20 p-6 text-sm">
              <h2 className="text-base font-semibold text-blue-400 mb-2">Compliance Evaluation</h2>
              {complianceResult.contradictions === 0 ? (
                <div className="text-emerald-400 font-bold">✅ All required security controls satisfied!</div>
              ) : (
                <div className="text-blue-300">
                  Evaluated {complianceResult.total_controls} controls. {complianceResult.passed} passed, {complianceResult.contradictions} contradictions found.
                </div>
              )}
            </div>
          )}

          {/* Render workflow cards only if analyzed */}
          {isAnalyzed && findings.map((finding, idx) => {
            if (idx > currentIndex) return null;

            const isActive = idx === currentIndex && !decisions[finding.id];
            const isProcessing = processingFindingId === finding.id;
            const decision = decisions[finding.id];

            return (
              <FindingCard
                key={finding.id}
                finding={finding}
                index={idx}
                totalFindings={findings.length}
                isActive={isActive}
                isProcessing={isProcessing}
                decision={decision}
                onDecision={handleDecision}
              />
            );
          })}

          {/* Final summary card */}
          {isAnalyzed && isAuditComplete && findings.length > 0 && (
            <AuditSummaryCard
              findings={findings}
              decisions={decisions}
              onRestart={handleRestart}
            />
          )}
        </div>
      </main>
    </div>
  );
}
