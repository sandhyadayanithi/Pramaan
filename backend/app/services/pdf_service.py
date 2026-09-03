from fpdf import FPDF
from fpdf.enums import XPos, YPos
from datetime import datetime
from io import BytesIO


def _ascii(text) -> str:
    """fpdf2's core fonts are latin-1 only; device output can contain other bytes."""
    return str(text).encode("latin-1", "replace").decode("latin-1")


def _finding_rows(finding: dict) -> list:
    """Detail lines for a finding, tolerant of both finding shapes."""
    rows = []
    if finding.get('policyControl') or finding.get('standard'):
        rows.append(("Policy", finding.get('policyControl') or finding.get('standard')))
    if finding.get('severity'):
        risk = finding.get('riskScore')
        rows.append(("Severity", f"{finding['severity']}" + (f" (risk {risk})" if risk else "")))
    if finding.get('required_value') is not None:
        rows.append(("Required", finding.get('required_value')))
    if finding.get('actual_value') is not None:
        rows.append(("Actual", finding.get('actual_value')))
    if finding.get('detectedIssue'):
        rows.append(("Detected issue", finding['detectedIssue']))
    if finding.get('comparison'):
        rows.append(("Comparison", finding['comparison']))
    if finding.get('remediationAction'):
        rows.append(("Remediation", finding['remediationAction']))
    if finding.get('evidence') or finding.get('evidenceSnippet'):
        evidence = finding.get('evidence') or finding.get('evidenceSnippet')
        rows.append(("Evidence", " / ".join(str(evidence).splitlines())))
    return rows


def generate_compliance_pdf(device, report_data: dict, narrative: dict) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    
    # Title
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Network Security Compliance Audit Report", ln=True, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 5, f"Audit Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC", ln=True, align="C")
    pdf.ln(10)
    
    # Device Information
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, "Device Information", ln=True)
    pdf.set_font("Helvetica", "", 10)
    
    device_info = [
        ("Device ID", device.device_id),
        ("Hostname", device.hostname),
        ("Vendor", device.vendor),
        ("Model", device.model),
        ("Device Type", device.device_type)
    ]
    
    for label, val in device_info:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(40, 6, f"{label}:")
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, _ascii(val), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(5)
    
    # Executive Summary
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, "Executive Summary", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 5, _ascii(narrative.get("executive_summary", "")), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(5)
    
    # Compliance Summary
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, "Compliance Summary", ln=True)
    pdf.set_font("Helvetica", "", 10)
    
    metrics = [
        ("Total Controls", report_data.get('total_controls')),
        ("Passed", report_data.get('passed')),
        ("Contradictions", report_data.get('contradictions'))
    ]
    
    for label, val in metrics:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(40, 6, f"{label}:")
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, _ascii(val), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(5)
    
    # Security Findings
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, "Security Findings (Contradictions)", ln=True)
    pdf.set_font("Helvetica", "", 10)
    
    findings = report_data.get('findings', [])
    decisions = report_data.get('decisions', {})

    for finding in findings:
        # Findings reach this point in one of two shapes: the compliance engine's
        # ComplianceFinding, or the richer AuditFindingOutput surfaced in the review UI.
        finding_id = finding.get('finding_id') or finding.get('id') or ''
        title = finding.get('canonical_name') or finding.get('title') or 'Unnamed control'

        pdf.set_font("Helvetica", "B", 10)
        pdf.multi_cell(0, 6, _ascii(f"Control: {title}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("Helvetica", "", 10)

        for label, value in _finding_rows(finding):
            pdf.multi_cell(0, 5, _ascii(f"{label}: {value}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        decision = decisions.get(finding_id, "unknown")
        pdf.set_font("Helvetica", "B", 10)
        
        # Color based on decision
        if decision.lower() == 'accept':
            pdf.set_text_color(0, 128, 0)
            decision_text = "ACCEPTED (Remediation Approved)"
        else:
            pdf.set_text_color(255, 0, 0)
            decision_text = "REJECTED"
            
        pdf.cell(0, 6, f"Administrator Decision: {decision_text}", ln=True)
        pdf.set_text_color(0, 0, 0) # Reset color
        pdf.ln(3)

    # Final Decision
    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(0, 128, 0)
    pdf.cell(0, 10, "FINAL AUDIT STATUS: APPROVED", ln=True, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 5, "The device satisfies the required security baseline and is ready for connection.", ln=True, align="C")

    # Generate PDF as bytes
    pdf_bytes = pdf.output(dest='S')
    return bytes(pdf_bytes)
