'use client';

import React, { useState, useEffect } from 'react';
import { AuditHeader } from '@/components/chat/AuditHeader';
import { FindingCard } from '@/components/chat/FindingCard';
import { AuditSummaryCard } from '@/components/chat/AuditSummaryCard';
import { MOCK_AUDIT_FINDINGS, MOCK_AUDIT_SESSION_ID } from '@/lib/mockAuditData';
import { AuditFinding, DecisionType, FindingDecision } from '@/types/audit';

export default function AuditChatWorkflowPage() {
  const [findings] = useState<AuditFinding[]>(MOCK_AUDIT_FINDINGS);
  const [decisions, setDecisions] = useState<Record<string, FindingDecision>>({});
  const [currentIndex, setCurrentIndex] = useState<number>(0);
  const [processingFindingId, setProcessingFindingId] = useState<string | null>(null);

  const isAuditComplete = currentIndex >= findings.length;

  const handleDecision = async (findingId: string, decision: DecisionType) => {
    if (processingFindingId) return;

    setProcessingFindingId(findingId);

    try {
      /*
       * TODO: BACKEND INTEGRATION POINT
       * Replace with API call to submit decision
       */
      await new Promise((resolve) => setTimeout(resolve, 500));

      const now = new Date();
      const formattedTimestamp = now.toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
      });

      const newDecision: FindingDecision = {
        findingId,
        decision,
        timestamp: formattedTimestamp,
        remediatedBy: 'Auditor',
        auditSessionId: MOCK_AUDIT_SESSION_ID,
        status: 'COMPLETED',
      };

      setDecisions((prev) => ({
        ...prev,
        [findingId]: newDecision,
      }));

      setCurrentIndex((prev) => prev + 1);
    } catch (error) {
      console.error('Decision submission error:', error);
    } finally {
      setProcessingFindingId(null);
    }
  };

  useEffect(() => {
    if (currentIndex > 0) {
      const timer = setTimeout(() => {
        if (isAuditComplete) {
          document.getElementById('card-audit-complete')?.scrollIntoView({
            behavior: 'smooth',
            block: 'center',
          });
        } else {
          const nextFinding = findings[currentIndex];
          if (nextFinding) {
            document.getElementById(`card-${nextFinding.id}`)?.scrollIntoView({
              behavior: 'smooth',
              block: 'center',
            });
          }
        }
      }, 80);

      return () => clearTimeout(timer);
    }
  }, [currentIndex, isAuditComplete, findings]);

  const handleRestart = () => {
    setDecisions({});
    setCurrentIndex(0);
    setProcessingFindingId(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const completedCount = Object.keys(decisions).length;

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 antialiased">
      <AuditHeader completedCount={completedCount} totalCount={findings.length} />

      <main className="mx-auto max-w-2xl px-4 py-8">
        <div className="space-y-4">
          {/* Render workflow cards */}
          {findings.map((finding, idx) => {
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
          {isAuditComplete && (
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
