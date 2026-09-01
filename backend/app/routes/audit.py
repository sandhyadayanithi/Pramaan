from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas.audit import NormalizeRequest, NormalizeResponse, NormalizedControl
from app.schemas.compliance import ComplianceRequest, ComplianceResult
from app.services import claude_service, matching_service, compliance_service, extraction_service

router = APIRouter(tags=["audit"])

@router.post("/audit/{device_id}/normalize", response_model=NormalizeResponse)
def normalize_configuration(device_id: str, request: NormalizeRequest, db: Session = Depends(get_db)):
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
        
    extracted_settings = extraction_service.parse_configuration(request.actual_configuration)
    normalized_controls = []
    
    for setting in extracted_settings:
        match_result = matching_service.find_best_canonical_match(setting, db)
        
        if match_result["match_found"]:
            control = match_result["control"]
            print(f"[Normalization] Successfully matched '{setting.source_field}' to existing control '{control.canonical_name}' (Confidence: {match_result['confidence']}). Skipping Claude API.")
            normalized_controls.append(
                NormalizedControl(
                    control_id=control.control_id,
                    canonical_name=control.canonical_name,
                    actual_value=setting.value,
                    source_field=setting.source_field,
                    security_meaning=setting.security_meaning,
                    match_confidence=match_result["confidence"],
                    status="matched"
                )
            )
        else:
            print(f"[Normalization] No adequate match for '{setting.source_field}' (Max confidence: {match_result['confidence']}). Calling Claude API to propose new control.")
            proposal = claude_service.propose_new_control(setting)
            normalized_controls.append(
                NormalizedControl(
                    canonical_name=proposal.get("canonical_name", "PROPOSED_NEW_CONTROL"),
                    actual_value=setting.value,
                    source_field=setting.source_field,
                    security_meaning=setting.security_meaning,
                    match_confidence=match_result["confidence"],
                    status="new_control_proposed"
                )
            )
            
    return NormalizeResponse(
        device_id=device_id,
        normalized_configuration=normalized_controls
    )

@router.post("/audit/{device_id}/compliance", response_model=ComplianceResult)
def run_compliance(device_id: str, request: ComplianceRequest, db: Session = Depends(get_db)):
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
        
    required_config = device.required_configuration or {}
    
    return compliance_service.evaluate_compliance(
        device_id=device_id,
        required_config=required_config,
        normalized_config=request.normalized_configuration
    )
