from pydantic import BaseModel
from typing import List, Any, Optional, Literal


class ComplianceFinding(BaseModel):
    finding_id: str
    control_id: Optional[str] = None
    canonical_name: str
    description: str
    required_value: Any
    actual_value: Any
    comparison: str
    severity: str
    evidence: str
    # Tristate: PASS/PASSED for summary; contradictions and unverified get their own entries
    status: Literal["PASS", "PASSED", "CONTRADICTION", "UNVERIFIED"]


class ComplianceResult(BaseModel):
    device_id: str
    total_controls: int
    passed: int
    contradictions: int
    unverified: int
    # Derived final status:
    #   APPROVED     — all controls passed, zero unresolved contradictions, zero unverified
    #   INCOMPATIBLE — at least one unresolved CONTRADICTION remains
    #   NEEDS_REVIEW — no unresolved contradictions but at least one UNVERIFIED control
    audit_status: Literal["APPROVED", "INCOMPATIBLE", "NEEDS_REVIEW"]
    findings: List[ComplianceFinding]


class ComplianceRequest(BaseModel):
    normalized_configuration: List[dict]
