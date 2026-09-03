export type SeverityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
export type DecisionType = 'accept' | 'reject';
export type DecisionStatus = 'pending' | 'processing' | 'accepted' | 'rejected';

export interface ComplianceFinding {
  finding_id: string;
  control_id?: string;
  canonical_name: string;
  description: string;
  required_value: any;
  actual_value: any;
  comparison: string;
  severity: SeverityLevel;
  evidence: string;
  status: string;
}

export interface ComplianceResult {
  device_id: string;
  total_controls: number;
  passed: number;
  contradictions: number;
  findings: ComplianceFinding[];
}

export interface AuditFinding {
  id: string;
  /** Present when the finding came from the compliance engine rather than normalize. */
  canonical_name?: string;
  resourceName: string;
  resourceType: 'Router' | 'Firewall' | 'Switch' | 'Cloud Infrastructure' | 'Gateway';
  vendor: string;
  policyControl: string;
  standard: string;
  title: string;
  detectedIssue: string;
  severity: SeverityLevel;
  riskScore: number;
  evidenceSnippet: string;
  evidenceLanguage: string;
  aiExplanation: string;
  remediationAction: string;
  proposedConfigDiff?: {
    before: string;
    after: string;
  };
  impactAssessment: string;
}

export interface FindingDecision {
  findingId: string;
  decision: DecisionType;
  timestamp: string;
  remediatedBy: string;
  auditSessionId: string;
  status: 'COMPLETED';
}

export interface AuditSessionSummary {
  sessionId: string;
  environment: string;
  complianceStandard: string;
  totalFindings: number;
  acceptedCount: number;
  rejectedCount: number;
  pendingCount: number;
  overallStatus: 'IN_PROGRESS' | 'COMPLIANT' | 'NON_COMPLIANT' | 'EXCEPTIONS_PENDING';
}
