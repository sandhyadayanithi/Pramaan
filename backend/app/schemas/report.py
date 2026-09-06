from pydantic import BaseModel
from typing import List, Dict, Any

class ReportRequest(BaseModel):
    device_id: str
    total_controls: int
    passed: int
    contradictions: int
    unverified: int = 0
    audit_status: str = "APPROVED"
    findings: List[Dict[str, Any]]
    decisions: Dict[str, str]  # finding_id -> 'accept' | 'reject'
