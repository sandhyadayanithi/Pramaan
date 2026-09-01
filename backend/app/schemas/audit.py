from pydantic import BaseModel, Field
from typing import List, Any, Optional, Dict


class ExtractedSetting(BaseModel):
    source_field: str
    security_meaning: str
    value: Any
    data_type: str
    category: str


class NormalizeRequest(BaseModel):
    session_id: Optional[str] = None
    actual_configuration: Optional[str] = None


class NormalizedControl(BaseModel):
    control_id: Optional[str] = None
    canonical_name: str
    actual_value: Any
    source_field: Optional[str] = None
    security_meaning: Optional[str] = None
    match_confidence: Optional[float] = None
    status: str  # e.g., 'matched', 'new_control_proposed'


class AuditFindingOutput(BaseModel):
    id: str
    resourceName: str
    resourceType: str
    vendor: str
    policyControl: str
    standard: str
    title: str
    detectedIssue: str
    severity: str
    riskScore: float
    evidenceSnippet: str
    evidenceLanguage: str
    aiExplanation: str
    remediationAction: str
    proposedConfigDiff: Optional[Dict[str, str]] = None
    impactAssessment: str


class NormalizeResponse(BaseModel):
    device_id: str
    session_id: Optional[str] = None
    normalized_configuration: List[NormalizedControl]
    findings: List[AuditFindingOutput] = []
