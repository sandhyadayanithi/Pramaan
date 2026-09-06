export type SeverityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';
export type DecisionType = 'accept' | 'reject';
export type DecisionStatus = 'pending' | 'processing' | 'accepted' | 'rejected';
export type ComplianceStatus = 'PASS' | 'CONTRADICTION' | 'UNVERIFIED';
export type AuditStatus = 'APPROVED' | 'INCOMPATIBLE' | 'NEEDS_REVIEW';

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
  status: ComplianceStatus;
}

export interface ComplianceResult {
  device_id: string;
  total_controls: number;
  passed: number;
  contradictions: number;
  unverified: number;
  audit_status: AuditStatus;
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
  /** Tristate compliance outcome — drives Accept/Reject visibility */
  complianceStatus?: ComplianceStatus;
  /** For UNVERIFIED: the required value the control needs */
  requiredValue?: any;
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
