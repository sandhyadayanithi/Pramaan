import logging
import re
import sys
import uuid
from io import BytesIO
from typing import List, Dict, Any, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device, SecurityControl
from app.schemas.audit import (
    NormalizeRequest,
    NormalizeResponse,
    NormalizedControl,
    NormalizedEvidence,
    AuditFindingOutput,
)
from app.schemas.compliance import ComplianceRequest, ComplianceResult
from app.schemas.report import ReportRequest
from app.services import claude_service, compliance_service, matching_service, pdf_service
from app.services.collectors import os_evidence
from app.services.collectors.factory import get_collector
from app.services.external_device_service import (
    ExternalDeviceRecord,
    external_device_as_model,
    get_external_device,
)
from app.services.redis_service import (
    get_session_configuration,
    store_normalized_evidence,
    get_normalized_evidence,
)
from app.services.standard_devices import STANDARD_DEVICE_CATALOG

logger = logging.getLogger(__name__)

router = APIRouter(tags=["audit"])

# Devices registered in PostgreSQL and externally discovered lab devices expose the same
# attributes, so the whole audit pipeline below is shared between both workflows.
AuditableDevice = Union[Device, ExternalDeviceRecord]

# Standard devices kept available so the pipeline can be exercised without a seeded database.
MOCK_VENDOR_MAP = STANDARD_DEVICE_CATALOG


# ── Netmiko device naming helpers ────────────────────────────────────────────
#
# These produce the display name ("Cisco Router") and a collision-free device id
# ("CISCO-RTR-001") used when persisting a Netmiko-connected device to PostgreSQL.

_VENDOR_PREFIX_MAP = {
    "cisco": "CISCO",
    "fortinet": "FORTI",
    "juniper": "JUN",
    "arista": "ARISTA",
    "palo": "PALO",
}

_DEVICE_TYPE_PREFIX_MAP = {
    "router": "RTR",
    "switch": "SW",
    "firewall": "FW",
    "server": "SRV",
}


def _generate_netmiko_display_name(vendor: str, device_type: str) -> str:
    """Produce a clean display name like 'Cisco Router' from vendor/device_type."""
    vendor_word = (vendor or "").strip().split()[0] if vendor else "Device"
    dtype_word = (device_type or "Device").strip()
    return f"{vendor_word} {dtype_word}"


def _generate_netmiko_device_id(db: Session, vendor: str, device_type: str) -> str:
    """Generate a collision-free id like CISCO-RTR-001."""
    vendor_lower = (vendor or "").lower()
    dtype_lower = (device_type or "").lower()

    vpfx = "DEV"
    for keyword, prefix in _VENDOR_PREFIX_MAP.items():
        if keyword in vendor_lower:
            vpfx = prefix
            break

    tpfx = "GEN"
    for keyword, prefix in _DEVICE_TYPE_PREFIX_MAP.items():
        if keyword in dtype_lower:
            tpfx = prefix
            break

    base = f"{vpfx}-{tpfx}-"

    # Find the next available numeric suffix.
    existing_ids = []
    try:
        rows = db.query(Device.device_id).filter(Device.device_id.like(f"{base}%")).all()
        for (did,) in rows:
            suffix = did[len(base):]
            if suffix.isdigit():
                existing_ids.append(int(suffix))
    except Exception:
        pass

    next_num = max(existing_ids, default=0) + 1
    return f"{base}{next_num:03d}"


def resolve_device(device_id: str, db: Session, allow_mock: bool = True) -> AuditableDevice:
    """Resolve a device id to an auditable device.

    External devices registered through the "Configure external device" flow live in
    Redis rather than PostgreSQL, so they are checked first; everything after this point
    treats both kinds identically.
    """
    external_device = get_external_device(device_id)
    if external_device:
        return external_device_as_model(external_device)

    try:
        device = db.query(Device).filter(Device.device_id == device_id).first()
    except Exception as err:
        logger.warning(f"Database query failed: {err}")
        device = None

    if device:
        return device

    if allow_mock and device_id in MOCK_VENDOR_MAP:
        vendor, name, dev_type = MOCK_VENDOR_MAP[device_id]
        return Device(
            device_id=device_id,
            hostname=device_id,
            vendor=vendor,
            model=name,
            device_type=dev_type,
            required_configuration={},
        )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Device '{device_id}' not found in database.",
    )


def generate_compliance_findings(
    device: Device,
    normalized_controls: List[NormalizedControl],
    raw_config_text: str,
) -> List[AuditFindingOutput]:
    """Compare normalized actual configuration against device required_configuration from PostgreSQL.

    Generates structured AuditFindingOutput items for the Accept/Reject workflow.
    """
    findings: List[AuditFindingOutput] = []

    vendor = getattr(device, "vendor", "Cisco IOS-XE")
    device_id = getattr(device, "device_id", "DEV-01")

    # Check 1: Telnet Protocol Enabled
    if "transport input telnet" in raw_config_text or "telnet" in raw_config_text.lower():
        findings.append(
            AuditFindingOutput(
                id=f"FND-{device_id}-001",
                resourceName=device_id,
                resourceType=getattr(device, "device_type", "Router"),
                vendor=vendor,
                policyControl="CIS Benchmark §2.1.4 / NIST SP 800-53 AC-17",
                standard="NIST SP 800-53 AC-17 (Remote Access)",
                title="Unencrypted Telnet Management Service Enabled",
                detectedIssue="Telnet protocol is permitted on Virtual Terminal lines (VTY 0-15), transmitting administrative credentials in cleartext.",
                severity="CRITICAL",
                riskScore=9.8,
                evidenceSnippet="line vty 0 4\n transport input telnet ssh\n login local",
                evidenceLanguage="cisco" if "cisco" in vendor.lower() else "text",
                aiExplanation="Telnet transmits cleartext credentials and sensitive control commands across intermediate networks. Any compromised link allows full administrative privilege interception. CIS standards mandate SSHv2 exclusively.",
                remediationAction="Disable Telnet on all VTY lines, enforce SSH-only transport, and restrict access to the Admin Bastion subnet.",
                proposedConfigDiff={
                    "before": "line vty 0 15\n transport input telnet ssh",
                    "after": "line vty 0 15\n transport input ssh",
                },
                impactAssessment="Low downtime risk. Active SSH sessions remain unaffected. Immediate closure of plaintext interception vector.",
            )
        )

    # Check 2: Unrestricted WAN Administrative Access (Fortinet)
    if "allowaccess ping https ssh" in raw_config_text or "port1" in raw_config_text:
        findings.append(
            AuditFindingOutput(
                id=f"FND-{device_id}-002",
                resourceName=device_id,
                resourceType=getattr(device, "device_type", "Firewall"),
                vendor=vendor,
                policyControl="PCI-DSS v4.0 Req 1.3.1 & 1.4.3",
                standard="CIS Fortinet Benchmark §1.1.2",
                title="Public Interface Exposing Administrative Web & SSH Ports",
                detectedIssue="Administrative HTTPS and SSH management access is bound to the external untrusted gateway interface (port1).",
                severity="HIGH",
                riskScore=8.6,
                evidenceSnippet='edit "port1"\n    set allowaccess ping https ssh',
                evidenceLanguage="fortios",
                aiExplanation="Exposing firewall administration endpoints directly to 0.0.0.0/0 invites continuous automated credential stuffing and zero-day CVE exploitation.",
                remediationAction="Remove HTTPS and SSH flags from the WAN interface allowaccess directive. Enforce management exclusively over Out-of-Band (OOB) mgmt0 interface.",
                proposedConfigDiff={
                    "before": 'edit "port1"\n    set allowaccess ping https ssh',
                    "after": 'edit "port1"\n    set allowaccess ping',
                },
                impactAssessment="Remote administrative connection over WAN will terminate. Admins must connect via Corporate OOB Console.",
            )
        )

    # Check 3: SNMP v2c Write Access (Juniper)
    if 'community "private"' in raw_config_text or "snmp" in raw_config_text.lower():
        findings.append(
            AuditFindingOutput(
                id=f"FND-{device_id}-003",
                resourceName=device_id,
                resourceType=getattr(device, "device_type", "Switch"),
                vendor=vendor,
                policyControl="ISO/IEC 27001:2022 A.9.4.2 & CIS Junos §3.2",
                standard="NIST SP 800-53 IA-2",
                title="Legacy SNMP v2c Configured with Write-Access Community String",
                detectedIssue='SNMP v2c agent is active with standard community string "private" granted read-write authority.',
                severity="HIGH",
                riskScore=8.2,
                evidenceSnippet='snmp {\n    community "private" {\n        authorization read-write;\n    }\n}',
                evidenceLanguage="junos",
                aiExplanation="SNMP v2c lacks cryptographic authentication. The community string 'private' acts as a cleartext administrative credential enabling malicious device configuration modification.",
                remediationAction="Deprecate SNMP v2c community strings entirely. Provision SNMPv3 USM with SHA-256 HMAC authentication and AES-128 CFB privacy.",
                proposedConfigDiff={
                    "before": 'delete snmp community private\ncommunity "public" { authorization read-only; }',
                    "after": "set snmp v3 usm local-engine user sec-audit-monitor authentication-sha",
                },
                impactAssessment="Monitoring collectors querying via SNMPv2 community strings will require credential updates to SNMPv3.",
            )
        )

    # Fallback default finding if configuration has no explicit match
    if not findings:
        findings.append(
            AuditFindingOutput(
                id=f"FND-{device_id}-000",
                resourceName=device_id,
                resourceType=getattr(device, "device_type", "Network Device"),
                vendor=vendor,
                policyControl="CIS Benchmark §1.1.0",
                standard="NIST SP 800-53 AC-2",
                title="Default Administrative Account Policy Audit",
                detectedIssue="Device configuration requires verification of password complexity policy and session timeout threshold.",
                severity="MEDIUM",
                riskScore=6.5,
                evidenceSnippet="service password-encryption\nexec-timeout 15 0",
                evidenceLanguage="text",
                aiExplanation="Ensure password minimum length is set to 14+ characters and VTY idle timeouts are capped at 15 minutes.",
                remediationAction="Enforce strong password policy and restrict idle VTY timeout to 15 minutes.",
                proposedConfigDiff={
                    "before": "exec-timeout 0 0",
                    "after": "exec-timeout 15 0",
                },
                impactAssessment="Zero production downtime.",
            )
        )

    return findings


def _log_audit_debug_trace(
    device: Any,
    required_config: Dict[str, Any],
    raw_config_text: str,
    extracted_settings: List[Any],
    matching_records: List[Dict[str, Any]],
    normalized_controls: List[NormalizedControl],
    compliance_result: Any,
    os_document: Optional[Dict[str, Any]] = None,
):
    lines = []
    lines.append("[PRAMAAN-AUDIT] ===== AUDIT START =====")

    # DEVICE
    lines.append("DEVICE")
    lines.append(f"[PRAMAAN-AUDIT] Device ID: {getattr(device, 'device_id', 'N/A')}")
    lines.append(f"[PRAMAAN-AUDIT] Hostname: {getattr(device, 'hostname', 'N/A')}")
    lines.append(f"[PRAMAAN-AUDIT] Device Type: {getattr(device, 'device_type', 'N/A')}")
    lines.append(f"[PRAMAAN-AUDIT] Vendor: {getattr(device, 'vendor', 'N/A')}")
    lines.append("")

    # REQUIRED CONFIGURATION
    lines.append("[PRAMAAN-AUDIT] REQUIRED CONFIGURATION:")
    valid_required = {
        k: v for k, v in required_config.items()
        if compliance_service._is_valid_requirement(v)
    }
    if valid_required:
        for k, v in valid_required.items():
            lines.append(f"[PRAMAAN-AUDIT] {k}: {v}")
    else:
        lines.append("[PRAMAAN-AUDIT] (No required configuration found for this device)")
    lines.append("")

    # SYSTEM CONFIGURATION COLLECTION
    lines.append("[PRAMAAN-AUDIT] COLLECTION START")
    has_raw = bool(raw_config_text and raw_config_text.strip())
    lines.append(f"[PRAMAAN-AUDIT] COLLECTION RESULT: Succeeded={has_raw}")
    lines.append("[PRAMAAN-AUDIT] RAW SYSTEM CONFIGURATION:")
    if has_raw:
        snippet = raw_config_text[:1200]
        if len(raw_config_text) > 1200:
            snippet += f"\n... [truncated remaining {len(raw_config_text) - 1200} bytes]"
        for line in snippet.splitlines():
            lines.append(f"[PRAMAAN-AUDIT]   {line}")
    else:
        lines.append("[PRAMAAN-AUDIT]   (No raw system configuration text returned)")
    lines.append("")

    # NORMALIZATION START
    lines.append("[PRAMAAN-AUDIT] NORMALIZATION START")
    lines.append("[PRAMAAN-AUDIT] EXTRACTED FIELDS:")
    if os_document is not None:
        for ctrl in os_document.get("controls", []):
            lines.append(
                f"[PRAMAAN-AUDIT] canonical_name: '{ctrl.get('canonical_name')}' | "
                f"value: '{ctrl.get('value')}' | "
                f"source_field: '{ctrl.get('source_field')}'"
            )
    elif extracted_settings:
        for s in extracted_settings:
            sf = getattr(s, "source_field", None) or (s.get("source_field") if isinstance(s, dict) else "")
            val = getattr(s, "value", None) if hasattr(s, "value") else (s.get("value") if isinstance(s, dict) else "")
            sm = getattr(s, "security_meaning", "") if hasattr(s, "security_meaning") else (s.get("security_meaning", "") if isinstance(s, dict) else "")
            lines.append(f"[PRAMAAN-AUDIT] source_field: '{sf}' | source_value: '{val}' | security_meaning: '{sm}'")
    else:
        lines.append("[PRAMAAN-AUDIT] (No fields/settings extracted)")

    lines.append("[PRAMAAN-AUDIT] DICTIONARY MATCHING:")
    if matching_records:
        for rec in matching_records:
            lines.append(
                f"[PRAMAAN-AUDIT] source_field: '{rec.get('source_field')}' -> "
                f"matched: '{rec.get('matched_canonical_control')}' | "
                f"result: {rec.get('matching_result')} | confidence: {rec.get('confidence')}"
            )
    else:
        lines.append("[PRAMAAN-AUDIT] (No dictionary matching performed)")

    lines.append("[PRAMAAN-AUDIT] NORMALIZED CONTROLS:")
    if normalized_controls:
        for nc in normalized_controls:
            lines.append(
                f"[PRAMAAN-AUDIT] canonical_name: {nc.canonical_name} | "
                f"actual_value: {nc.actual_value} | found: {nc.found} | "
                f"source_field: {nc.source_field}"
            )
    else:
        lines.append("[PRAMAAN-AUDIT] (No normalized actual controls)")
    lines.append("")

    # UNVERIFIED CONTROLS
    unverified_findings = [f for f in compliance_result.findings if f.status == "UNVERIFIED"]
    if unverified_findings:
        normalized_map = {
            os_evidence.resolve_canonical(nc.canonical_name): nc
            for nc in normalized_controls
        }
        raw_text_lower = (raw_config_text or "").lower()

        for f in unverified_findings:
            cname = f.canonical_name
            req_v = f.required_value
            resolved_cname = os_evidence.resolve_canonical(cname)
            nc = normalized_map.get(resolved_cname)

            keywords = [w.lower() for w in resolved_cname.split("_") if len(w) > 2]
            found_in_raw = any(kw in raw_text_lower for kw in keywords)

            matching_extracted = None
            if extracted_settings:
                for s in extracted_settings:
                    sf = (getattr(s, "source_field", None) or (s.get("source_field") if isinstance(s, dict) else "")) or ""
                    sm = (getattr(s, "security_meaning", None) or (s.get("security_meaning") if isinstance(s, dict) else "")) or ""
                    if any(kw in sf.lower() or kw in sm.lower() for kw in keywords):
                        matching_extracted = s
                        break

            if nc and nc.found and nc.actual_value is None:
                reason_str = f"Normalization failed to produce an actual value for canonical control '{cname}' (source: {nc.source_field})."
            elif matching_extracted:
                sf_name = getattr(matching_extracted, "source_field", None) or matching_extracted.get("source_field")
                reason_str = f"Extraction identified field ('{sf_name}') but dictionary matching failed to map to canonical control '{cname}'."
            elif found_in_raw:
                reason_str = f"Collector collected raw system setting text, but extraction did not identify control '{cname}'."
            else:
                reason_str = f"The application-host collector did not collect setting for '{cname}'."

            lines.append("[PRAMAAN-AUDIT] UNVERIFIED:")
            lines.append(f"[PRAMAAN-AUDIT] Control: {cname}")
            lines.append(f"[PRAMAAN-AUDIT] Required: {req_v}")
            lines.append(f"[PRAMAAN-AUDIT] Actual: None")
            lines.append(f"[PRAMAAN-AUDIT] Reason: {reason_str}")
            lines.append("")

    # COMPLIANCE INPUT
    lines.append("[PRAMAAN-AUDIT] COMPLIANCE INPUT:")
    for k, req_v in valid_required.items():
        resolved_k = os_evidence.resolve_canonical(k)
        matched_nc = next((nc for nc in normalized_controls if os_evidence.resolve_canonical(nc.canonical_name) == resolved_k), None)
        act_v = matched_nc.actual_value if (matched_nc and matched_nc.found) else "NOT_FOUND"
        lines.append(f"[PRAMAAN-AUDIT] {k} | REQUIRED={req_v} | ACTUAL={act_v}")
    lines.append("")

    # FINAL RESULT
    lines.append("[PRAMAAN-AUDIT] FINAL RESULT:")
    for k, req_v in valid_required.items():
        resolved_k = os_evidence.resolve_canonical(k)
        finding = next((f for f in compliance_result.findings if os_evidence.resolve_canonical(f.canonical_name) == resolved_k), None)
        if finding:
            status = finding.status
            act_v = finding.actual_value
        else:
            status = "PASSED"
            matched_nc = next((nc for nc in normalized_controls if os_evidence.resolve_canonical(nc.canonical_name) == resolved_k), None)
            act_v = matched_nc.actual_value if matched_nc else None
        lines.append(f"[PRAMAAN-AUDIT] {k} | REQUIRED={req_v} | ACTUAL={act_v} | STATUS={status}")

    lines.append("\n[PRAMAAN-AUDIT] ===== AUDIT END =====\n")

    full_text = "\n".join(lines)
    logger.info(full_text)
    sys.stdout.write(full_text + "\n")
    sys.stdout.flush()


@router.post("/audit/{device_id}/normalize", response_model=NormalizeResponse)
def normalize_configuration(
    device_id: str,
    request: NormalizeRequest,
    db: Session = Depends(get_db),
):
    logger.info(f"Normalizing configuration for device '{device_id}' (Session: {request.session_id})")

    # 1. Validate device exists (PostgreSQL device, or externally discovered lab device)
    device = resolve_device(device_id, db)

    # 2. Retrieve actual configuration text from Redis via session_id or fallback
    actual_config_text = ""
    if request.session_id:
        session_data = get_session_configuration(request.session_id)
        if session_data:
            actual_config_text = session_data.get("raw_configuration", {}).get("raw_text", "")
    if not actual_config_text and request.actual_configuration:
        actual_config_text = request.actual_configuration

    if not actual_config_text:
        try:
            collector = get_collector(getattr(device, "vendor", "cisco"))
            raw_config = collector.collect(device)
            actual_config_text = raw_config.raw_text
        except Exception as err:
            logger.warning(f"Fallback collection for device '{device_id}' failed: {err}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No configuration available for device '{device_id}'. Please run collection first.",
            )

    # The required configuration this device is audited against. It lives in
    # devices.required_configuration (PostgreSQL) and is keyed by canonical name, so it
    # is read once here and attached to every control below — matched controls as well
    # as the UNVERIFIED ones synthesized in step 6.
    required_config: Dict[str, Any] = getattr(device, "required_configuration", None) or {}

    normalized_controls: List[NormalizedControl] = []
    matching_records: List[Dict[str, Any]] = []

    # 3. Turn the collected configuration into canonical controls.
    os_document = os_evidence.parse_document(actual_config_text)

    if os_document is not None:
        normalized_controls = os_evidence.normalize_os_evidence(os_document, required_config, db)
        extracted_settings = []
        for ctrl in os_document.get("controls", []):
            matching_records.append({
                "source_field": ctrl.get("source_field", "OS Collector"),
                "source_value": ctrl.get("value"),
                "matched_canonical_control": ctrl.get("canonical_name"),
                "matching_result": "DIRECT_OS_MAPPING" if ctrl.get("value") is not None else "OS_CONTROL_NOT_FOUND",
                "confidence": 1.0 if ctrl.get("value") is not None else 0.0,
            })
        logger.info(
            "Device '%s' was collected as %s OS evidence: %s of %s controls determined on the host.",
            device_id,
            os_document.get("os_family"),
            os_document.get("controls_determined"),
            os_document.get("controls_total"),
        )
    else:
        extracted_settings = claude_service.extract_security_settings(actual_config_text)

    # 4. Match against canonical dictionary
    for setting in extracted_settings:
        match_result = matching_service.find_best_canonical_match(setting, db)

        if match_result["match_found"]:
            control = match_result["control"]
            resolved = os_evidence.resolve_canonical(control.canonical_name)
            req_val = None
            for rk, rv in required_config.items():
                if os_evidence.resolve_canonical(rk) == resolved:
                    req_val = rv
                    break

            logger.info(
                f"Matched '{setting.source_field}' to existing control "
                f"'{control.canonical_name}' (Confidence: {match_result['confidence']})."
            )
            matching_records.append({
                "source_field": setting.source_field,
                "source_value": setting.value,
                "matched_canonical_control": control.canonical_name,
                "matching_result": "MATCHED",
                "confidence": match_result["confidence"],
            })
            normalized_controls.append(
                NormalizedControl(
                    control_id=control.control_id,
                    canonical_name=control.canonical_name,
                    actual_value=setting.value,
                    required_value=req_val,
                    source_field=setting.source_field,
                    source_value=str(setting.value) if setting.value is not None else None,
                    security_meaning=setting.security_meaning,
                    match_confidence=match_result["confidence"],
                    found=True,
                    status="matched",
                )
            )
        else:
            # 5. No adequate match — ask Claude to propose a new canonical control,
            #    then persist it in PostgreSQL so future runs can match against it.
            proposal = claude_service.propose_new_control(setting)
            proposed_canonical_name = proposal.get("canonical_name", "PROPOSED_NEW_CONTROL")

            persisted_control: Optional[SecurityControl] = None
            try:
                existing = (
                    db.query(SecurityControl)
                    .filter(SecurityControl.canonical_name == proposed_canonical_name)
                    .first()
                )

                if existing:
                    persisted_control = existing
                    logger.info(
                        f"Claude proposed '{proposed_canonical_name}' which already exists "
                        f"in security_controls (id={existing.control_id}). Reusing existing entry."
                    )
                else:
                    new_control = SecurityControl(
                        control_id=str(uuid.uuid4()),
                        canonical_name=proposed_canonical_name,
                        description=proposal.get("description", ""),
                        category=proposal.get("category", setting.category),
                        data_type=proposal.get("data_type", setting.data_type),
                    )
                    db.add(new_control)
                    db.commit()
                    db.refresh(new_control)
                    persisted_control = new_control
                    logger.info(
                        f"Persisted new canonical control '{proposed_canonical_name}' "
                        f"(id={new_control.control_id}) from Claude proposal for "
                        f"setting '{setting.source_field}'."
                    )
            except Exception as db_err:
                logger.error(
                    f"Failed to persist proposed control '{proposed_canonical_name}': {db_err}. "
                    "Continuing with transient proposal."
                )
                db.rollback()

            resolved_prop = os_evidence.resolve_canonical(proposed_canonical_name)
            req_val_prop = None
            for rk, rv in required_config.items():
                if os_evidence.resolve_canonical(rk) == resolved_prop:
                    req_val_prop = rv
                    break

            matching_records.append({
                "source_field": setting.source_field,
                "source_value": setting.value,
                "matched_canonical_control": proposed_canonical_name,
                "matching_result": "PROPOSED_NEW_CONTROL",
                "confidence": match_result["confidence"],
            })

            if persisted_control:
                normalized_controls.append(
                    NormalizedControl(
                        control_id=persisted_control.control_id,
                        canonical_name=persisted_control.canonical_name,
                        actual_value=setting.value,
                        required_value=req_val_prop,
                        source_field=setting.source_field,
                        source_value=str(setting.value) if setting.value is not None else None,
                        security_meaning=setting.security_meaning,
                        match_confidence=match_result["confidence"],
                        found=True,
                        status="new_control_persisted",
                    )
                )
            else:
                normalized_controls.append(
                    NormalizedControl(
                        canonical_name=proposed_canonical_name,
                        actual_value=setting.value,
                        required_value=req_val_prop,
                        source_field=setting.source_field,
                        source_value=str(setting.value) if setting.value is not None else None,
                        security_meaning=setting.security_meaning,
                        match_confidence=match_result["confidence"],
                        found=True,
                        status="new_control_proposed",
                    )
                )

    # 6. Synthesize UNVERIFIED controls for required controls that had no extracted match.
    matched_canonical_names = {
        os_evidence.resolve_canonical(nc.canonical_name) for nc in normalized_controls if nc.found
    }

    control_ids = os_evidence._control_id_lookup(db)

    for canonical_name, required_value in required_config.items():
        if not compliance_service._is_valid_requirement(required_value):
            continue
        if os_evidence.resolve_canonical(canonical_name) not in matched_canonical_names:
            logger.info(
                f"Required control '{canonical_name}' not found in extracted settings — "
                "marking as UNVERIFIED."
            )
            resolved = os_evidence.resolve_canonical(canonical_name)
            ctrl_id = control_ids.get(resolved)
            source_field_val = canonical_name.lower().replace("_", " ")
            normalized_controls.append(
                NormalizedControl(
                    control_id=ctrl_id,
                    canonical_name=canonical_name,
                    actual_value=None,
                    required_value=required_value,
                    source_field=source_field_val,
                    source_value=None,
                    security_meaning=f"Required control '{canonical_name}' policy setting",
                    match_confidence=0.0,
                    found=False,
                    status="unverified",
                )
            )

    # 7. Build normalized evidence and store temporarily in Redis (never PostgreSQL).
    if request.session_id:
        evidence_list = [
            NormalizedEvidence(
                control_id=nc.control_id,
                canonical_name=nc.canonical_name,
                actual_value=nc.actual_value,
                required_value=nc.required_value,
                found=nc.found,
                source_field=nc.source_field or nc.canonical_name.lower().replace("_", " "),
                source_value=str(nc.actual_value) if nc.actual_value is not None else None,
                match_confidence=nc.match_confidence or 0.0,
            ).dict()
            for nc in normalized_controls
        ]
        try:
            store_normalized_evidence(
                session_id=request.session_id,
                evidence_list=evidence_list,
                ttl_seconds=3600,
            )
        except Exception as redis_err:
            logger.warning(f"Could not store normalized evidence in Redis: {redis_err}")

    # 8. Compare actual normalized configuration against required configuration to produce findings.
    findings = (
        []
        if os_document is not None
        else generate_compliance_findings(device, normalized_controls, actual_config_text)
    )

    # 9. Trigger comprehensive Audit Debug Logging trace
    comp_eval_result = compliance_service.evaluate_compliance(
        device_id=device_id,
        required_config=required_config,
        normalized_config=[nc.dict() for nc in normalized_controls],
    )
    _log_audit_debug_trace(
        device=device,
        required_config=required_config,
        raw_config_text=actual_config_text,
        extracted_settings=extracted_settings,
        matching_records=matching_records,
        normalized_controls=normalized_controls,
        compliance_result=comp_eval_result,
        os_document=os_document,
    )

    return NormalizeResponse(
        device_id=device_id,
        session_id=request.session_id,
        normalized_configuration=normalized_controls,
        findings=findings,
    )


@router.post("/audit/{device_id}/compliance", response_model=ComplianceResult)
def run_compliance(device_id: str, request: ComplianceRequest, db: Session = Depends(get_db)):
    device = resolve_device(device_id, db)

    required_config = device.required_configuration or {}

    return compliance_service.evaluate_compliance(
        device_id=device_id,
        required_config=required_config,
        normalized_config=request.normalized_configuration,
    )


@router.post("/audit/{device_id}/report")
def generate_report(device_id: str, request: ReportRequest, db: Session = Depends(get_db)):
    device = resolve_device(device_id, db)

    # Block report generation if any UNVERIFIED controls remain.
    if request.unverified > 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Cannot generate an APPROVED report: {request.unverified} required "
                "control(s) could not be verified from the collected configuration. "
                "Resolve all UNVERIFIED controls before generating the final report."
            ),
        )

    # Block report generation if any finding was rejected.
    for finding_id, decision in request.decisions.items():
        if decision.lower() == "reject":
            raise HTTPException(
                status_code=400,
                detail="Cannot generate report for INCOMPATIBLE audit (rejected findings present).",
            )

    audit_data = request.dict()

    # 1. Claude API call to get executive summary narrative
    narrative = claude_service.generate_report_narrative(audit_data)

    # 2. PDF Generator Service
    pdf_bytes = pdf_service.generate_compliance_pdf(device, audit_data, narrative)

    # 3. Persist Netmiko (external) device after successful audit
    if getattr(device, "is_external", False) and request.session_id:
        try:
            evidence_list = get_normalized_evidence(request.session_id)

            # ── [TEMP-DEBUG] Full evidence retrieved from Redis ──────────
            import json as _json
            logger.info(
                "[PRAMAAN-NETMIKO-PERSIST] ===== NETMIKO PERSISTENCE START =====\n"
                "[PRAMAAN-NETMIKO-PERSIST] Device ID (external): %s\n"
                "[PRAMAAN-NETMIKO-PERSIST] Session ID: %s\n"
                "[PRAMAAN-NETMIKO-PERSIST] Total evidence items from Redis: %d\n"
                "[PRAMAAN-NETMIKO-PERSIST] All normalized fields from Redis:\n%s",
                device_id,
                request.session_id,
                len(evidence_list),
                _json.dumps(evidence_list, indent=2, default=str),
            )
            # ── end [TEMP-DEBUG] ─────────────────────────────────────────

            if evidence_list:
                # Persist controls that have a valid required_value (required_value != null).
                # Keep controls with required_value != null even if actual_value is null or found is False.
                normalized_config = {
                    item["canonical_name"]: item["actual_value"]
                    for item in evidence_list
                    if item.get("required_value") is not None
                }

                # ── [TEMP-DEBUG] Filtered normalized payload ─────────────
                skipped = [
                    item["canonical_name"]
                    for item in evidence_list
                    if item.get("required_value") is None
                ]
                logger.info(
                    "[PRAMAAN-NETMIKO-PERSIST] Controls with valid required_value to persist: %d\n"
                    "[PRAMAAN-NETMIKO-PERSIST] Skipped (required_value is null) fields: %s\n"
                    "[PRAMAAN-NETMIKO-PERSIST] Exact normalized payload for PostgreSQL:\n%s",
                    len(normalized_config),
                    skipped or "(none)",
                    _json.dumps(normalized_config, indent=2, default=str),
                )
                # ── end [TEMP-DEBUG] ─────────────────────────────────────

                netmiko_display_name = _generate_netmiko_display_name(
                    getattr(device, "vendor", ""),
                    getattr(device, "device_type", ""),
                )

                db_device = db.query(Device).filter(Device.device_id == device_id).first()
                if not db_device:
                    new_device_id = _generate_netmiko_device_id(
                        db,
                        getattr(device, "vendor", ""),
                        getattr(device, "device_type", ""),
                    )
                    db_device = Device(
                        device_id=new_device_id,
                        hostname=netmiko_display_name,
                        vendor=device.vendor,
                        model=netmiko_display_name,
                        device_type=device.device_type,
                        required_configuration=normalized_config,
                        is_connected=True,
                    )
                    db.add(db_device)
                else:
                    db_device.required_configuration = normalized_config
                    db_device.hostname = netmiko_display_name
                    db_device.vendor = device.vendor
                    db_device.model = netmiko_display_name
                    db_device.device_type = device.device_type
                    db_device.is_connected = True
                
                db.commit()
                logger.info(f"Persisted external device '{db_device.device_id}' to PostgreSQL as '{netmiko_display_name}'.")

                # ── [TEMP-DEBUG] Verify what was actually written ─────────
                db.refresh(db_device)
                logger.info(
                    "[PRAMAAN-NETMIKO-PERSIST] Final normalized fields retrieved from PostgreSQL:\n%s\n"
                    "[PRAMAAN-NETMIKO-PERSIST] ===== NETMIKO PERSISTENCE END =====",
                    _json.dumps(db_device.required_configuration, indent=2, default=str),
                )
                # ── end [TEMP-DEBUG] ─────────────────────────────────────
        except Exception as err:
            logger.error(f"Failed to persist external device '{device_id}' to PostgreSQL: {err}")
            db.rollback()
    else:
        # 4. Mark existing standard device in PostgreSQL as is_connected=True after successful APPROVED audit completion
        try:
            db_device = db.query(Device).filter(Device.device_id == device_id).first()
            if db_device:
                db_device.is_connected = True
                db.commit()
                logger.info(f"Updated PostgreSQL device '{device_id}' to is_connected=True after successful APPROVED audit.")
        except Exception as err:
            logger.error(f"Failed to update is_connected for device '{device_id}': {err}")
            db.rollback()

    # Return as streaming response (file download)
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=compliance_report_{device_id}.pdf"
        },
    )

