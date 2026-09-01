from pydantic import BaseModel, Field
from typing import List, Any, Optional

class ExtractedSetting(BaseModel):
    source_field: str
    security_meaning: str
    value: Any
    data_type: str
    category: str

class NormalizeRequest(BaseModel):
    actual_configuration: str

class NormalizedControl(BaseModel):
    control_id: Optional[str] = None
    canonical_name: str
    actual_value: Any
    source_field: Optional[str] = None
    security_meaning: Optional[str] = None
    match_confidence: Optional[float] = None
    status: str  # e.g., 'matched', 'new_control_proposed'

class NormalizeResponse(BaseModel):
    device_id: str
    normalized_configuration: List[NormalizedControl]
