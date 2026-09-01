from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas.audit import NormalizeRequest, NormalizeResponse, NormalizedControl
from app.services import claude_service, matching_service

router = APIRouter(tags=["audit"])

@router.post("/audit/{device_id}/normalize", response_model=NormalizeResponse)
def normalize_configuration(device_id: str, request: NormalizeRequest, db: Session = Depends(get_db)):
    # 1. Validate device exists
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
        
    # 2. Extract settings via Claude
    extracted_settings = claude_service.extract_security_settings(request.actual_configuration)
    
    normalized_controls = []
    
    # 3. Match against canonical dictionary
    for setting in extracted_settings:
        match_result = matching_service.find_best_canonical_match(setting, db)
        
        if match_result["match_found"]:
            control = match_result["control"]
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
            # 4. Propose new control if no adequate match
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
