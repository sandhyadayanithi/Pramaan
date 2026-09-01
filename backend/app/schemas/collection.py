from typing import Any, Dict
from pydantic import BaseModel


class CollectionResponse(BaseModel):
    success: bool
    session_id: str
    device_id: str
    vendor: str
    collected_at: str
    ttl_seconds: int
    config_size_bytes: int
    message: str


class SessionConfigResponse(BaseModel):
    session_id: str
    device_id: str
    raw_configuration: Dict[str, Any]
    ttl_remaining_seconds: int


class SessionDeletedResponse(BaseModel):
    success: bool
    message: str
    session_id: str
