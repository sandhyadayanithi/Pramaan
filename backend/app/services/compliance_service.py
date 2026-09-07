import re
from typing import Any, Optional, Tuple, Set, Dict, List
import uuid

from app.schemas.compliance import ComplianceResult, ComplianceFinding
from app.schemas.audit import NormalizedControl
from app.services.collectors.os_evidence import resolve_canonical


DURATION_REGEX = re.compile(
    r'^(?:(?P<hours>\d+(?:\.\d+)?)\s*h(?:ours?)?)?\s*'
    r'(?:(?P<minutes>\d+(?:\.\d+)?)\s*m(?:in(?:ute)?s?)?)?\s*'
    r'(?:(?P<seconds>\d+(?:\.\d+)?)\s*s(?:ec(?:ond)?s?)?)?$',
    re.IGNORECASE
)


def _to_bool(val: Any) -> Optional[bool]:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        if val == 1:
            return True
        if val == 0:
            return False
        return None
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("true", "yes", "enabled", "active", "on", "1", "permitted", "allowed"):
            return True
        if s in ("false", "no", "disabled", "inactive", "off", "0", "denied", "forbidden", "not_found"):
            return False
    return None


def _parse_duration_seconds(val: Any) -> Optional[float]:
    """Parse a value (int, float, or duration string like '15m0s', '10m', '300s') into seconds."""
    if isinstance(val, (int, float)):
        f_val = float(val)
        return f_val * 60.0 if f_val <= 120 else f_val
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            f_val = float(s)
            return f_val * 60.0 if f_val <= 120 else f_val
        except ValueError:
            pass

        match = DURATION_REGEX.match(s)
        if match and any(match.groupdict().values()):
            hours = float(match.group("hours") or 0)
            minutes = float(match.group("minutes") or 0)
            seconds = float(match.group("seconds") or 0)
            return hours * 3600.0 + minutes * 60.0 + seconds
    return None


def _parse_number(val: Any) -> Optional[float]:
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val.strip())
        except ValueError:
            return None
    return None


def _to_set(val: Any) -> Optional[Set[str]]:
    if isinstance(val, (list, tuple, set)):
        return {str(x).strip().lower() for x in val if x is not None}
    if isinstance(val, str) and "," in val:
        return {x.strip().lower() for x in val.split(",") if x.strip()}
    return None


def _compare_values(required: Any, actual: Any, canonical_name: str = "") -> Tuple[bool, str]:
    """Evaluate whether ACTUAL satisfies REQUIRED.

    Returns (is_compliant, comparison_description).
    """
    if required is None or required == "":
        return True, "no specific requirement specified"

    req_type: Optional[str] = None
    target_required = required

    if isinstance(required, dict) and "type" in required and "value" in required:
        req_type = str(required["type"]).lower()
        target_required = required["value"]

    # 1. Boolean evaluation
    req_bool = _to_bool(target_required)
    act_bool = _to_bool(actual)

    if req_bool is not None and act_bool is not None:
        is_equal = (req_bool == act_bool)
        desc = f"actual ({actual} -> {act_bool}) == required ({target_required} -> {req_bool})"
        return is_equal, desc

    # 2. Duration / Timeout evaluation
    name_upper = canonical_name.upper()
    is_timeout = any(kw in name_upper for kw in ("TIMEOUT", "IDLE", "INTERVAL", "MAX_AGE", "EXPIRE"))

    act_dur = _parse_duration_seconds(actual)
    req_dur = _parse_duration_seconds(target_required)

    if act_dur is not None and req_dur is not None and (is_timeout or req_type in ("max", "min")):
        mode = req_type or ("max" if is_timeout else "exact")
        if mode == "max":
            compliant = act_dur <= req_dur
            desc = f"actual duration ({actual} = {act_dur/60:.1f}m) <= required max ({target_required} = {req_dur/60:.1f}m)"
            return compliant, desc
        elif mode == "min":
            compliant = act_dur >= req_dur
            desc = f"actual duration ({actual} = {act_dur/60:.1f}m) >= required min ({target_required} = {req_dur/60:.1f}m)"
            return compliant, desc
        elif mode == "exact":
            compliant = abs(act_dur - req_dur) < 1e-6
            desc = f"actual duration ({actual}) == required ({target_required})"
            return compliant, desc

    # 3. General Numeric evaluation
    act_num = _parse_number(actual)
    req_num = _parse_number(target_required)

    if act_num is not None and req_num is not None:
        mode = req_type
        if not mode:
            if any(kw in name_upper for kw in ("MIN", "LENGTH", "COMPLEXITY", "QUALITY")):
                mode = "min"
            elif any(kw in name_upper for kw in ("MAX", "LIMIT", "THRESHOLD")):
                mode = "max"
            else:
                mode = "exact"

        if mode == "min":
            compliant = act_num >= req_num
            desc = f"actual ({actual} -> {act_num}) >= required min ({target_required} -> {req_num})"
            return compliant, desc
        elif mode == "max":
            compliant = act_num <= req_num
            desc = f"actual ({actual} -> {act_num}) <= required max ({target_required} -> {req_num})"
            return compliant, desc
        else:
            compliant = (act_num == req_num)
            desc = f"actual ({actual} -> {act_num}) == required ({target_required} -> {req_num})"
            return compliant, desc

    # 4. Set / List / Multi-value evaluation
    act_set = _to_set(actual)
    req_set = _to_set(target_required)
    if act_set is not None or req_set is not None:
        act_s = act_set if act_set is not None else {str(actual).strip().lower()}
        req_s = req_set if req_set is not None else {str(target_required).strip().lower()}
        compliant = req_s.issubset(act_s)
        desc = f"actual ({actual}) satisfies required set ({target_required})"
        return compliant, desc

    # 5. Case-insensitive String comparison
    str_actual = str(actual).strip().lower()
    str_required = str(target_required).strip().lower()
    compliant = (str_actual == str_required)
    desc = f"actual ({actual}) == required ({target_required})"
    return compliant, desc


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
        resolved_name = resolve_canonical(canonical_name)
        ctrl = normalized_map.get(resolved_name)
        target_name = ctrl.get("canonical_name") if (ctrl and ctrl.get("canonical_name")) else resolved_name

        # ── UNVERIFIED: control required but not found in actual configuration ──
        if ctrl is None or not ctrl.get("found", True) or ctrl.get("actual_value") is None:
            unverified += 1
            findings.append(
                ComplianceFinding(
                    finding_id=f"F-{uuid.uuid4().hex[:6]}",
                    control_id=ctrl.get("control_id") if ctrl else None,
                    canonical_name=target_name,
                    description=f"{target_name} could not be verified from the collected configuration",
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

        is_compliant, comparison_str = _compare_values(req_val, actual_val, target_name)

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
                    canonical_name=target_name,
                    description=f"{target_name} does not meet requirements",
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

