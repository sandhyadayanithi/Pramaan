from pydantic import BaseModel
from typing import List, Dict, Any

class ReportRequest(BaseModel):
    device_id: str
    total_controls: int
    passed: int
    contradictions: int
    findings: List[Dict[str, Any]]
    decisions: Dict[str, str] # finding_id -> 'accept' | 'reject'
