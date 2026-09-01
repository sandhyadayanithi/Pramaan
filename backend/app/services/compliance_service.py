from typing import Any
import uuid

from app.schemas.compliance import ComplianceResult, ComplianceFinding
from app.schemas.audit import NormalizedControl

def _compare_values(required: Any, actual: Any) -> tuple[bool, str]:
    if isinstance(required, dict) and "type" in required and "value" in required:
        req_type = required["type"]
        req_val = required["value"]
        
        try:
            if req_type == "min":
                return float(actual) >= float(req_val), f"actual ({actual}) >= required min ({req_val})"
            elif req_type == "max":
                return float(actual) <= float(req_val), f"actual ({actual}) <= required max ({req_val})"
            elif req_type == "exact":
                return actual == req_val, f"actual ({actual}) == required ({req_val})"
            else:
                return actual == req_val, f"actual ({actual}) == required ({req_val})"
        except (ValueError, TypeError):
            return False, f"type mismatch for comparison (required: {req_val}, actual: {actual})"
    else:
        # Scalar exact match
        return actual == required, f"actual ({actual}) == required ({required})"

def evaluate_compliance(device_id: str, required_config: dict, normalized_config: list[dict]) -> ComplianceResult:
    findings = []
    passed = 0
    contradictions = 0
    total_controls = len(required_config)
    
    normalized_map = {ctrl["canonical_name"]: ctrl for ctrl in normalized_config}
    
    for canonical_name, req_val in required_config.items():
        if canonical_name not in normalized_map:
            findings.append(ComplianceFinding(
                finding_id=f"F-{uuid.uuid4().hex[:6]}",
                canonical_name=canonical_name,
                description=f"{canonical_name} must be configured",
                required_value=req_val,
                actual_value="NOT_FOUND",
                comparison="actual = NOT_FOUND",
                severity="HIGH",
                evidence="Control missing from actual configuration",
                status="PENDING"
            ))
            contradictions += 1
            continue
            
        actual_ctrl = normalized_map[canonical_name]
        actual_val = actual_ctrl.get("actual_value")
        source_field = actual_ctrl.get("source_field", "Unknown source")
        
        is_compliant, comparison_str = _compare_values(req_val, actual_val)
        
        if is_compliant:
            passed += 1
        else:
            findings.append(ComplianceFinding(
                finding_id=f"F-{uuid.uuid4().hex[:6]}",
                control_id=actual_ctrl.get("control_id"),
                canonical_name=canonical_name,
                description=f"{canonical_name} does not meet requirements",
                required_value=req_val,
                actual_value=actual_val,
                comparison=comparison_str,
                severity="HIGH",
                evidence=f"Source setting: {source_field}",
                status="PENDING"
            ))
            contradictions += 1
            
    return ComplianceResult(
        device_id=device_id,
        total_controls=total_controls,
        passed=passed,
        contradictions=contradictions,
        findings=findings
    )
