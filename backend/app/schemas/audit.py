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
    # The value this device's policy demands for the control, read from
    # devices.required_configuration in PostgreSQL. None when the device policy
    # does not cover the control at all.
    required_value: Any = None
    source_field: Optional[str] = None
    source_value: Optional[str] = None
    security_meaning: Optional[str] = None
    match_confidence: Optional[float] = None
    # found=True  → actual value was detected in the collected configuration
    # found=False → required canonical control had no matching extracted setting (UNVERIFIED)
    found: bool = True
    status: str  # 'matched' | 'new_control_persisted' | 'new_control_proposed' | 'unverified'


class NormalizedEvidence(BaseModel):
    """
    Traceable evidence record for a single canonical control.
    Stored TEMPORARILY in Redis under session:{session_id}:evidence.
    NEVER persisted in PostgreSQL.
    """
    control_id: Optional[str] = None
    canonical_name: str
    actual_value: Any
    required_value: Any = None
    found: bool
    source_field: Optional[str] = None
    source_value: Optional[str] = None
    match_confidence: float = 0.0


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
