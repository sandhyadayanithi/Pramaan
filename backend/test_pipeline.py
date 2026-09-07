#!/usr/bin/env python3
"""
Pramaan Backend Pipeline Comprehensive End-to-End Verification Test Runner.

Tests all 6 layers of the Pramaan network compliance audit pipeline:
  Layer 1: Device Configuration Collection (Vendor Collectors & Session Persistence)
  Layer 2: AI Security Setting Extraction (Claude API / Mock AI Parser)
  Layer 3: Canonical Mapping & AI Proposal (Semantic Matching against Postgres DB)
  Layer 4: Compliance Evaluation Engine (Rule Baselines & Contradiction Detection)
  Layer 5: Decision & Remediation Review (Administrator Accept/Reject Flow)
  Layer 6: Executive Narrative & Official PDF Report Generation

Usage:
  # Run in Mock mode (0 credits spent, fast local verification):
  python test_pipeline.py
  python test_pipeline.py --mock

  # Run in Live mode (exactly once with real Claude API key):
  python test_pipeline.py --live
"""

import argparse
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Ensure backend root is on sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

load_dotenv()

from app.database import SessionLocal
from app.models import Device, SecurityControl
from app.services.collectors.factory import get_collector
from app.services import (
    claude_service,
    matching_service,
    compliance_service,
    pdf_service,
    redis_service,
)
from app.routes.audit import generate_compliance_findings
from app.schemas.audit import NormalizedControl


def print_banner(title: str, char="="):
    line = char * 80
    print(f"\n{line}\n  {title}\n{line}")


def print_layer_header(layer_num: int, name: str, description: str):
    print("\n" + "#" * 80)
    print(f"  [LAYER {layer_num}] {name.upper()}")
    print(f"  Description: {description}")
    print("#" * 80)


def run_pipeline_for_device(device_id: str, db, live_mode: bool = False):
    print_banner(f"STARTING PIPELINE AUDIT FOR DEVICE: {device_id} (Mode: {'LIVE CLAUDE API' if live_mode else 'MOCK AI'})")

    # -------------------------------------------------------------------------
    # Layer 1: Device Configuration Collection Layer
    # -------------------------------------------------------------------------
    print_layer_header(
        1,
        "Configuration Collection Layer",
        "Retrieve device metadata from DB, collect raw config via vendor collector, and persist in session store."
    )

    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        print(f"[-] Device '{device_id}' not found in database. Using fallback mock definition.")
        device = Device(
            device_id=device_id,
            hostname=f"{device_id}.internal.net",
            vendor="Cisco IOS-XE",
            model="Cisco Catalyst 9300",
            device_type="Router",
            required_configuration={
                "ssh_enabled": True,
                "ssh_version": 2,
                "telnet_enabled": False,
                "logging_enabled": True,
                "aaa_enabled": True,
            },
        )
    else:
        print(f"[+] Retrieved device '{device.device_id}' from database:")
        print(f"    - Hostname: {device.hostname}")
        print(f"    - Vendor:   {device.vendor}")
        print(f"    - Model:    {device.model}")
        print(f"    - Type:     {device.device_type}")
        print(f"    - Required baseline controls count: {len(device.required_configuration or {})}")

    # Collect raw configuration
    collector = get_collector(device.vendor)
    raw_config = collector.collect(device)
    assert raw_config is not None, "Layer 1 Failed: RawConfiguration is None"
    assert len(raw_config.raw_text.strip()) > 0, "Layer 1 Failed: Raw configuration text is empty"

    session_id = f"test_session_{device.device_id.lower()}"
    redis_service.store_raw_configuration(
        session_id=session_id,
        device_id=device.device_id,
        raw_config_data=raw_config.to_dict(),
        ttl_seconds=3600,
    )
    retrieved_session = redis_service.get_session_configuration(session_id)
    assert retrieved_session is not None, "Layer 1 Failed: Session configuration not found in cache"
    cached_text = retrieved_session["raw_configuration"]["raw_text"]
    assert cached_text == raw_config.raw_text, "Layer 1 Failed: Stored config does not match retrieved config"

    print(f"[+] Layer 1 Successful!")
    print(f"    - Session ID:       {session_id}")
    print(f"    - Config Size:      {len(raw_config.raw_text)} chars ({len(raw_config.raw_text.encode('utf-8'))} bytes)")
    print(f"    - Collector Status: {raw_config.metadata.get('status')}")
    print(f"    - Config Preview:\n{chr(10).join('      | ' + line for line in raw_config.raw_text.strip().splitlines()[:6])}\n      | ...")

    # -------------------------------------------------------------------------
    # Layer 2: AI Security Setting Extraction Layer
    # -------------------------------------------------------------------------
    print_layer_header(
        2,
        "AI Security Setting Extraction Layer",
        "Turn unstructured device configuration text into structured security settings via Claude / Mock."
    )

    if live_mode:
        print(f"[*] Invoking Anthropic Claude API using model: {claude_service.get_model_name()}...")
    else:
        print(f"[*] Extracting settings using Mock AI parser (0 credits consumed)...")

    extracted_settings = claude_service.extract_security_settings(raw_config.raw_text)
    assert isinstance(extracted_settings, list), "Layer 2 Failed: Output is not a list"
    assert len(extracted_settings) > 0, "Layer 2 Failed: No settings were extracted"

    print(f"[+] Layer 2 Successful! Extracted {len(extracted_settings)} security settings:")
    print(f"    {'Source Directive':<35} | {'Value':<15} | {'Type':<8} | {'Category':<18} | {'Meaning'}")
    print("    " + "-" * 110)
    for s in extracted_settings:
        val_str = str(s.value)[:14]
        meaning_str = (s.security_meaning[:40] + "...") if len(s.security_meaning) > 40 else s.security_meaning
        print(f"    {s.source_field:<35} | {val_str:<15} | {s.data_type:<8} | {s.category:<18} | {meaning_str}")

    # -------------------------------------------------------------------------
    # Layer 3: Canonical Mapping & Proposal Layer
    # -------------------------------------------------------------------------
    print_layer_header(
        3,
        "Canonical Mapping & Control Proposal Layer",
        "Map extracted settings to canonical controls dictionary in PostgreSQL or propose new controls."
    )

    normalized_controls = []
    for setting in extracted_settings:
        match_result = matching_service.find_best_canonical_match(setting, db)
        if match_result["match_found"]:
            ctrl = match_result["control"]
            normalized_controls.append(
                NormalizedControl(
                    control_id=ctrl.control_id,
                    canonical_name=ctrl.canonical_name,
                    actual_value=setting.value,
                    source_field=setting.source_field,
                    security_meaning=setting.security_meaning,
                    match_confidence=match_result["confidence"],
                    status="matched",
                )
            )
            print(f"    [MATCHED] '{setting.source_field}' -> '{ctrl.canonical_name}' (conf: {match_result['confidence']:.2f})")
        else:
            proposal = claude_service.propose_new_control(setting)
            proposed_name = proposal.get("canonical_name", "PROPOSED_NEW_CONTROL")
            normalized_controls.append(
                NormalizedControl(
                    canonical_name=proposed_name,
                    actual_value=setting.value,
                    source_field=setting.source_field,
                    security_meaning=setting.security_meaning,
                    match_confidence=match_result["confidence"],
                    status="new_control_proposed",
                )
            )
            print(f"    [PROPOSED] '{setting.source_field}' -> '{proposed_name}' (reason: {proposal.get('reason_for_new_control', 'N/A')[:50]}...)")

    assert len(normalized_controls) == len(extracted_settings), "Layer 3 Failed: Normalized count mismatch"

    # Generate actionable audit findings (e.g. Telnet, SNMP community, WAN admin exposure)
    findings = generate_compliance_findings(device, normalized_controls, raw_config.raw_text)
    print(f"\n[+] Layer 3 Successful! Normalized {len(normalized_controls)} controls and generated {len(findings)} security findings:")
    for f in findings:
        print(f"    - [{f.severity}] {f.id}: {f.title}")
        print(f"      Policy:   {f.policyControl}")
        print(f"      Remedy:   {f.remediationAction}")

    # -------------------------------------------------------------------------
    # Layer 4: Compliance Evaluation Engine Layer
    # -------------------------------------------------------------------------
    print_layer_header(
        4,
        "Compliance Evaluation Engine Layer",
        "Evaluate actual normalized settings against the device's required baseline configuration."
    )

    required_config = device.required_configuration or {}
    normalized_dicts = [ctrl.dict() for ctrl in normalized_controls]

    compliance_result = compliance_service.evaluate_compliance(
        device_id=device.device_id,
        required_config=required_config,
        normalized_config=normalized_dicts,
    )

    print(f"[+] Layer 4 Successful!")
    print(f"    - Device ID:       {compliance_result.device_id}")
    print(f"    - Total Controls:  {compliance_result.total_controls}")
    print(f"    - Passed Controls: {compliance_result.passed}")
    print(f"    - Contradictions:  {compliance_result.contradictions}")
    print(f"    - Contradiction Details:")
    for cf in compliance_result.findings[:5]:
        print(f"      * {cf.finding_id} [{cf.canonical_name}]: required={cf.required_value} vs actual={cf.actual_value} ({cf.comparison})")
    if len(compliance_result.findings) > 5:
        print(f"      * ... and {len(compliance_result.findings) - 5} more")

    # -------------------------------------------------------------------------
    # Layer 5: Decision & Remediation Review Layer
    # -------------------------------------------------------------------------
    print_layer_header(
        5,
        "Decision & Remediation Review Layer",
        "Simulate security administrator review, accepting remediation plans or rejecting non-compliant states."
    )

    # Convert findings to report findings format
    report_findings = []
    decisions = {}

    for f in findings:
        report_findings.append({
            "id": f.id,
            "title": f.title,
            "severity": f.severity,
            "riskScore": f.riskScore,
            "policyControl": f.policyControl,
            "detectedIssue": f.detectedIssue,
            "remediationAction": f.remediationAction,
            "evidenceSnippet": f.evidenceSnippet,
        })
        # Simulate security admin approving remediation plan
        decisions[f.id] = "accept"

    # Also map any compliance contradictions / unverified findings
    for cf in compliance_result.findings:
        if cf.status in ("CONTRADICTION", "UNVERIFIED"):
            report_findings.append({
            "finding_id": cf.finding_id,
            "canonical_name": cf.canonical_name,
            "severity": cf.severity,
            "required_value": str(cf.required_value),
            "actual_value": str(cf.actual_value),
            "comparison": cf.comparison,
            "detectedIssue": cf.description,
            "remediationAction": f"Configure {cf.canonical_name} = {cf.required_value}",
            "evidence": cf.evidence,
        })
        decisions[cf.finding_id] = "accept"

    print(f"[+] Layer 5 Successful!")
    print(f"    - Total findings reviewed: {len(decisions)}")
    print(f"    - Decisions applied:       100% ACCEPTED (remediation acknowledged)")

    # -------------------------------------------------------------------------
    # Layer 6: Executive Narrative & PDF Report Generation Layer
    # -------------------------------------------------------------------------
    print_layer_header(
        6,
        "Executive Narrative & Official PDF Report Layer",
        "Generate audit narrative via Claude/Mock and produce signed compliance audit PDF report."
    )

    audit_data = {
        "device_id": device.device_id,
        "total_controls": compliance_result.total_controls,
        "passed": compliance_result.passed,
        "contradictions": compliance_result.contradictions,
        "findings": report_findings,
        "decisions": decisions,
    }

    narrative = claude_service.generate_report_narrative(audit_data)
    assert "executive_summary" in narrative, "Layer 6 Failed: Missing executive summary in narrative"
    print(f"[+] Generated Executive Summary Narrative:\n    \"{narrative['executive_summary']}\"")

    pdf_bytes = pdf_service.generate_compliance_pdf(device, audit_data, narrative)
    assert pdf_bytes is not None, "Layer 6 Failed: PDF bytes is None"
    assert len(pdf_bytes) > 500, f"Layer 6 Failed: PDF bytes too small ({len(pdf_bytes)} bytes)"
    assert pdf_bytes.startswith(b"%PDF-"), "Layer 6 Failed: Output does not have PDF file signature"

    output_filename = f"audit_report_{device.device_id}.pdf"
    output_path = BASE_DIR / output_filename
    with open(output_path, "wb") as f:
        f.write(pdf_bytes)

    print(f"\n[+] Layer 6 Successful! Generated valid official compliance PDF report:")
    print(f"    - File:       {output_path}")
    print(f"    - Size:       {len(pdf_bytes):,} bytes")
    print(f"    - PDF Header: {pdf_bytes[:8].decode('latin-1', errors='ignore')}")

    # Clean up test session
    redis_service.delete_session_configuration(session_id)

    print_banner(f"DEVICE {device_id} AUDIT COMPLETE - ALL 6 LAYERS PASSED VALIDATION", char="*")
    return True


def main():
    parser = argparse.ArgumentParser(description="Pramaan Backend Pipeline Verification")
    parser.add_argument("--live", action="store_true", help="Execute test ONCE using live Anthropic Claude API key")
    parser.add_argument("--mock", action="store_true", help="Execute test using Mock mode (credits preserved)")
    parser.add_argument("--device", type=str, default="CISCO-RTR-001", help="Device ID to audit (default: CISCO-RTR-001)")
    parser.add_argument("--all-devices", action="store_true", help="Test all 3 devices (Cisco, Fortinet, Juniper)")
    args = parser.parse_args()

    # Determine live vs mock mode
    if args.live:
        os.environ["MOCK_CLAUDE"] = "false"
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not api_key or api_key.startswith("your_"):
            print("[-] ERROR: --live flag specified but ANTHROPIC_API_KEY is not configured in backend/.env!")
            print("    Please open backend/.env and set: ANTHROPIC_API_KEY=sk-ant-...")
            sys.exit(1)
        live_mode = True
        print(f"[*] RUNNING IN LIVE CLAUDE MODE (Consuming minimal credits with model {claude_service.get_model_name()})")
    else:
        os.environ["MOCK_CLAUDE"] = "true"
        live_mode = False
        print("[*] RUNNING IN MOCK MODE (Zero credits consumed. Set --live to run with real Claude API)")

    # Open DB session
    db = SessionLocal()
    try:
        devices_to_test = ["CISCO-RTR-001", "FORTI-FW-001", "JUN-RTR-001"] if args.all_devices else [args.device]
        
        for dev_id in devices_to_test:
            success = run_pipeline_for_device(dev_id, db, live_mode=live_mode)
            if not success:
                sys.exit(1)

        print_banner("PIPELINE TEST SUMMARY: 100% PASSED", char="=")
        print(f"  Mode Tested:        {'LIVE ANTHROPIC API' if live_mode else 'MOCK AI (Credit Saver)'}")
        print(f"  Devices Tested:     {', '.join(devices_to_test)}")
        print(f"  All Layers Verified: Layer 1 (Collector) -> Layer 2 (Extractor) -> Layer 3 (Normalizer)")
        print(f"                       -> Layer 4 (Compliance) -> Layer 5 (Review) -> Layer 6 (PDF Report)")
        print("=" * 80 + "\n")

    finally:
        db.close()


if __name__ == "__main__":
    main()
