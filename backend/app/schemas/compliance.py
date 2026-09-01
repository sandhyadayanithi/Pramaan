from pydantic import BaseModel
from typing import List, Any, Optional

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
    status: str

class ComplianceResult(BaseModel):
    device_id: str
    total_controls: int
    passed: int
    contradictions: int
    findings: List[ComplianceFinding]

class ComplianceRequest(BaseModel):
    normalized_configuration: List[dict]
