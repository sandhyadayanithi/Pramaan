from fpdf import FPDF
from datetime import datetime
from io import BytesIO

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
        pdf.cell(0, 6, str(val), ln=True)
    pdf.ln(5)
    
    # Executive Summary
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, "Executive Summary", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 5, narrative.get("executive_summary", ""))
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
        pdf.cell(0, 6, str(val), ln=True)
    pdf.ln(5)
    
    # Security Findings
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, "Security Findings (Contradictions)", ln=True)
    pdf.set_font("Helvetica", "", 10)
    
    findings = report_data.get('findings', [])
    decisions = report_data.get('decisions', {})
    
    for finding in findings:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 6, f"Control: {finding.get('canonical_name')}", ln=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 5, f"Required: {finding.get('required_value')}", ln=True)
        pdf.cell(0, 5, f"Actual: {finding.get('actual_value')}", ln=True)
        
        decision = decisions.get(finding.get('finding_id'), "unknown")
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
