from typing import Any
import uuid

from app.schemas.compliance import ComplianceResult, ComplianceFinding
from app.schemas.audit import NormalizedControl


from app.services.collectors.os_evidence import resolve_canonical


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
        return actual == required, f"actual ({actual}) == required ({required})"


def evaluate_compliance(
    device_id: str,
    required_config: dict,
    normalized_config: list[dict],
) -> ComplianceResult:
    """Evaluate compliance with a tristate outcome per required control.

    PASS          — actual value found and satisfies the requirement.
    CONTRADICTION — actual value found but violates the requirement.
    UNVERIFIED    — required control had no matching actual value (found=False).

    Final audit_status:
      APPROVED     — all controls pass, no unverified controls.
      INCOMPATIBLE — at least one CONTRADICTION remains.
      NEEDS_REVIEW — no contradictions but at least one UNVERIFIED control.
    """
    findings = []
    passed = 0
    contradictions = 0
    unverified = 0
    total_controls = len(required_config)

    normalized_map = {
        resolve_canonical(ctrl["canonical_name"]): ctrl
        for ctrl in normalized_config
        if isinstance(ctrl, dict) and ctrl.get("canonical_name")
    }

    for canonical_name, req_val in required_config.items():
        ctrl = normalized_map.get(resolve_canonical(canonical_name))

        # ── UNVERIFIED: control required but not found in actual configuration ──
        if ctrl is None or not ctrl.get("found", True):
            unverified += 1
            findings.append(
                ComplianceFinding(
                    finding_id=f"F-{uuid.uuid4().hex[:6]}",
                    control_id=ctrl.get("control_id") if ctrl else None,
                    canonical_name=canonical_name,
                    description=f"{canonical_name} could not be verified from the collected configuration",
                    required_value=req_val,
                    actual_value=None,
                    comparison="actual = NOT_FOUND",
                    severity="MEDIUM",
                    evidence="Control not detected in actual configuration",
                    status="UNVERIFIED",
                )
            )
            continue

        actual_val = ctrl.get("actual_value")
        source_field = ctrl.get("source_field", "Unknown source")

        is_compliant, comparison_str = _compare_values(req_val, actual_val)

        if is_compliant:
            # ── PASS: emit no finding, just increment counter ──
            passed += 1
        else:
            # ── CONTRADICTION: value found but violates the requirement ──
            contradictions += 1
            findings.append(
                ComplianceFinding(
                    finding_id=f"F-{uuid.uuid4().hex[:6]}",
                    control_id=ctrl.get("control_id"),
                    canonical_name=canonical_name,
                    description=f"{canonical_name} does not meet requirements",
                    required_value=req_val,
                    actual_value=actual_val,
                    comparison=comparison_str,
                    severity="HIGH",
                    evidence=f"Source setting: {source_field}",
                    status="CONTRADICTION",
                )
            )

    # Derive the overall audit status
    if contradictions > 0:
        audit_status = "INCOMPATIBLE"
    elif unverified > 0:
        audit_status = "NEEDS_REVIEW"
    else:
        audit_status = "APPROVED"

    return ComplianceResult(
        device_id=device_id,
        total_controls=total_controls,
        passed=passed,
        contradictions=contradictions,
        unverified=unverified,
        audit_status=audit_status,
        findings=findings,
    )
