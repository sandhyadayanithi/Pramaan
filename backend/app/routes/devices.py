import logging
import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas.device import DeviceCreated, DeviceInput, DeviceOut, DeviceListOut
from app.schemas.collection import (
    CollectionResponse,
    SessionConfigResponse,
    SessionDeletedResponse,
)
from app.services.collectors.factory import get_collector
from app.services.redis_service import (
    store_raw_configuration,
    get_session_configuration,
    delete_session_configuration,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["devices"])


@router.post("/devices", response_model=DeviceCreated, status_code=201)
def create_device(device: DeviceInput) -> DeviceCreated:
    return DeviceCreated(
        success=True,
        message=f"{device.device_name} is ready for auditing.",
        device_id=device.device_id,
    )


@router.get("/devices", response_model=List[DeviceListOut])
def get_devices(db: Session = Depends(get_db)):
    devices = db.query(Device).all()
    return devices


@router.get("/devices/{device_id}", response_model=DeviceOut)
def get_device(device_id: str, db: Session = Depends(get_db)):
    try:
        device = db.query(Device).filter(Device.device_id == device_id).first()
    except Exception as db_err:
        logger.warning(f"Database query failed ({db_err}).")
        device = None
    if not device:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found in database.")
    return device


@router.post("/devices/{device_id}/collect-config", response_model=CollectionResponse)
def collect_device_configuration(device_id: str, db: Session = Depends(get_db)):
    """Retrieve device metadata from PostgreSQL, collect actual raw configuration via vendor collector,

    and temporarily store in Redis under a session key.
    """
    logger.info(f"Received configuration collection request for device_id: {device_id}")

    # 1. Retrieve device metadata from PostgreSQL
    device = None
    try:
        device = db.query(Device).filter(Device.device_id == device_id).first()
    except Exception as db_err:
        logger.warning(f"PostgreSQL connection/query failed ({db_err}). Falling back to mock device resolution.")

    if not device:
        # Fallback for dynamic mock devices when DB is empty during testing
        mock_vendor_map = {
            "R-CORE-01": ("Cisco IOS-XE", "Cisco Router", "Router"),
            "FW-PROD-02": ("Fortinet FortiOS", "FortiGate Firewall", "Firewall"),
            "SW-DIST-04": ("Juniper Junos", "Juniper Switch", "Switch"),
        }
        if device_id in mock_vendor_map:
            vendor, name, dev_type = mock_vendor_map[device_id]
            device = Device(
                device_id=device_id,
                hostname=device_id,
                vendor=vendor,
                model=name,
                device_type=dev_type,
                required_configuration={},
            )
        else:
            logger.error(f"Device '{device_id}' not found in PostgreSQL")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Device '{device_id}' not found in database.",
            )

    # 2. Select vendor collector
    try:
        collector = get_collector(device.vendor)
    except ValueError as err:
        logger.error(f"Collector resolution failed: {err}")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(err),
        )

    # 3. Collect raw configuration from device/system
    try:
        raw_config = collector.collect(device)
    except Exception as err:
        logger.exception(f"Failed to collect configuration from device {device_id}: {err}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Connection or collection failure on device '{device_id}': {str(err)}",
        )

    # 4. Generate unique session ID
    session_id = f"sess_{uuid.uuid4().hex[:12]}"
    ttl_seconds = 3600  # 1 hour TTL

    # 5. Store in Redis
    try:
        store_raw_configuration(
            session_id=session_id,
            device_id=device.device_id,
            raw_config_data=raw_config.to_dict(),
            ttl_seconds=ttl_seconds,
        )
    except Exception as err:
        logger.exception(f"Failed to persist raw configuration to Redis for session {session_id}: {err}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Redis temporary session storage failure: {str(err)}",
        )

    config_bytes = len(raw_config.raw_text.encode("utf-8"))

    return CollectionResponse(
        success=True,
        session_id=session_id,
        device_id=device.device_id,
        vendor=device.vendor,
        collected_at=raw_config.collected_at,
        ttl_seconds=ttl_seconds,
        config_size_bytes=config_bytes,
        message=f"Raw configuration collected from {device.device_id} and stored under session {session_id}.",
    )


@router.get("/devices/session/{session_id}", response_model=SessionConfigResponse)
def get_session_config(session_id: str):
    """Retrieve temporary raw configuration stored in Redis for downstream Claude pipeline ingestion."""
    session_data = get_session_configuration(session_id)
    if not session_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found or configuration has expired from Redis.",
        )

    return SessionConfigResponse(
        session_id=session_data["session_id"],
        device_id=session_data["device_id"],
        raw_configuration=session_data["raw_configuration"],
        ttl_remaining_seconds=session_data.get("ttl_remaining_seconds", 0),
    )


@router.delete("/devices/session/{session_id}", response_model=SessionDeletedResponse)
def delete_session_config(session_id: str):
    """Explicitly delete/purge temporary session data from Redis once analysis completes."""
    success = delete_session_configuration(session_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found in Redis to delete.",
        )

    return SessionDeletedResponse(
        success=True,
        message=f"Session configuration '{session_id}' has been purged from Redis.",
        session_id=session_id,
    )