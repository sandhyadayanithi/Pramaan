import logging
import uuid
import sys
import platform
import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas.device import (
    ConflictingSetting,
    ConnectionCheckInput,
    ConnectionCheckOut,
    DeviceBindInput,
    DeviceCreated,
    DeviceInput,
    DeviceListOut,
    DeviceOut,
    DiscoveryResponse,
)
from app.schemas.collection import (
    CollectionResponse,
    SessionConfigResponse,
    SessionDeletedResponse,
)
from app.services.collectors.factory import get_collector, get_os_collector
from app.services.external_device_service import (
    bind_lab_device,
    collect_external_configuration,
    discover_nearby_devices,
    get_external_device,
    register_external_device,
)
from app.services.redis_service import (
    store_raw_configuration,
    get_session_configuration,
    delete_session_configuration,
)
from app.services.standard_devices import STANDARD_DEVICE_CATALOG, standard_device_list

logger = logging.getLogger(__name__)

router = APIRouter(tags=["devices"])

EXTERNAL_DEVICE_MARKER = "External device"

# Hardcoded connection-conflict demo, standard devices only.
#
# The Cisco Router connects over SSH. The Fortinet firewall requires the opposite
# transport (ssh_enabled=false, telnet_enabled=true), which cannot be applied while the
# SSH-only router connection is live, so the Cisco firewall - SSH-based like the router -
# is recommended instead. Only this one pair is checked; every other selection, and every
# external device, is unaffected.
CONFLICT_DEMO_DEVICE_ID = "FORTI-FW-001"
CONFLICT_DEMO_CONNECTED_DEVICE_ID = "CISCO-RTR-001"
CONFLICT_DEMO_RECOMMENDED_DEVICE_ID = "CISCO-FW-001"
CONFLICT_DEMO_SETTINGS = ("ssh_enabled", "telnet_enabled")


def _discovery_summary(device_id: str, results: list) -> tuple[list, str, str | None]:
    """Turn raw probe results into (results, human message, auto-bound lab key)."""
    reachable = [r for r in results if r["reachable"]]

    if not reachable:
        tried = ", ".join(f"{r['lab_key']} ({r['host']})" for r in results) or "no candidates"
        return results, (
            f"No nearby device answered on SSH. Tried: {tried}. "
            f"Check that the lab is running and reachable from this machine."
        ), None

    if len(reachable) == 1:
        found = reachable[0]
        bind_lab_device(device_id, found["lab_key"])
        name = found.get("detected_hostname") or found["model"]
        return results, (
            f"Found {found['model']} '{name}' at {found['host']}. "
            f"Ready to collect its live configuration."
        ), found["lab_key"]

    names = ", ".join(f"{r['model']} at {r['host']}" for r in reachable)
    return results, (
        f"Found {len(reachable)} nearby devices matching this vendor: {names}. "
        f"Select which one to audit."
    ), None


@router.post("/devices", response_model=DeviceCreated, status_code=201)
def create_device(device: DeviceInput) -> DeviceCreated:
    if device.standard_device != EXTERNAL_DEVICE_MARKER:
        return DeviceCreated(
            success=True,
            message=f"{device.device_name} is ready for auditing.",
            device_id=device.device_id,
        )

    # External device: register the operator-entered details, then go look for the
    # matching simulated device on the network.
    try:
        register_external_device(
            device_id=device.device_id,
            device_name=device.device_name,
            vendor=device.vendor,
            connection=device.connection.model_dump() if device.connection else None,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    except Exception as err:
        logger.exception("Failed to register external device '%s': %s", device.device_id, err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Unable to register external device: {err}",
        )

    try:
        registered = get_external_device(device.device_id)
        results = discover_nearby_devices(registered)
        results, message, bound = _discovery_summary(device.device_id, results)
    except Exception as err:
        logger.exception("Nearby-device discovery failed for '%s': %s", device.device_id, err)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Device discovery failed for '{device.device_id}': {err}",
        )

    return DeviceCreated(
        success=True,
        message=message,
        device_id=device.device_id,
        is_external=True,
        discovered_devices=results,
        bound_lab_key=bound,
    )


@router.post("/devices/{device_id}/discover", response_model=DiscoveryResponse)
def discover_device(device_id: str) -> DiscoveryResponse:
    """Re-run the nearby-device scan for an already registered external device."""
    registered = get_external_device(device_id)
    if not registered:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"External device '{device_id}' is not registered (or its session expired).",
        )

    try:
        results = discover_nearby_devices(registered)
        results, message, bound = _discovery_summary(device_id, results)
    except Exception as err:
        logger.exception("Nearby-device discovery failed for '%s': %s", device_id, err)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Device discovery failed for '{device_id}': {err}",
        )

    return DiscoveryResponse(
        success=any(r["reachable"] for r in results),
        device_id=device_id,
        message=message,
        discovered_devices=results,
        bound_lab_key=bound,
    )


@router.post("/devices/{device_id}/bind", response_model=DeviceOut)
def bind_device(device_id: str, payload: DeviceBindInput) -> DeviceOut:
    """Lock an external device onto one of the devices found during discovery."""
    try:
        bound = bind_lab_device(device_id, payload.lab_key)
    except LookupError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))

    return DeviceOut(**bound)


@router.get("/devices", response_model=List[DeviceListOut])
def get_devices(db: Session = Depends(get_db)):
    """List the standard devices available for auditing.

    Falls back to the built-in catalog when PostgreSQL is unreachable so the landing page
    still renders - and, in particular, so the external-device workflow (which needs no
    database at all) stays reachable.
    """
    try:
        db.expire_all()
        devices = db.query(Device).all()
        for d in devices:
            logger.info(
                f"[PRAMAAN-DEVICES-DEBUG] Backend Device | device_id: {d.device_id} | hostname: {d.hostname} | vendor: {d.vendor} | model: {d.model} | device_type: {d.device_type} | is_connected: {d.is_connected}"
            )
    except Exception as db_err:
        logger.warning(
            "PostgreSQL unavailable (%s); serving the built-in standard device catalog.", db_err
        )
        return standard_device_list()

    return devices or standard_device_list()


def _conflict_demo_label(db: Session, device_id: str) -> str:
    """``Cisco Router``-style name for a standard device, falling back to its id."""
    try:
        device = db.query(Device).filter(Device.device_id == device_id).first()
    except Exception as db_err:
        logger.warning("Could not read '%s' for the conflict check (%s).", device_id, db_err)
        device = None

    if device:
        return f"{device.vendor} {device.device_type}"
    if device_id in STANDARD_DEVICE_CATALOG:
        vendor, _model, device_type = STANDARD_DEVICE_CATALOG[device_id]
        return f"{vendor} {device_type}"
    return device_id


def _conflicting_settings(db: Session, connected_id: str, requested_id: str) -> list[ConflictingSetting]:
    """Transport settings where the two devices' required configurations disagree."""
    try:
        rows = {
            device.device_id: (device.required_configuration or {})
            for device in db.query(Device)
            .filter(Device.device_id.in_([connected_id, requested_id]))
            .all()
        }
    except Exception as db_err:
        logger.warning("Could not compare required configurations (%s).", db_err)
        return []

    connected_config = rows.get(connected_id, {})
    requested_config = rows.get(requested_id, {})

    return [
        ConflictingSetting(
            setting=setting,
            connected_value=connected_config[setting],
            requested_value=requested_config[setting],
        )
        for setting in CONFLICT_DEMO_SETTINGS
        if setting in connected_config
        and setting in requested_config
        and connected_config[setting] != requested_config[setting]
    ]


@router.post("/devices/{device_id}/connection-check", response_model=ConnectionCheckOut)
def check_device_connection(
    device_id: str,
    payload: ConnectionCheckInput,
    db: Session = Depends(get_db),
) -> ConnectionCheckOut:
    """Report whether connecting to a standard device clashes with a live connection.

    Scoped to the single hardcoded demo pair (see CONFLICT_DEMO_* above): connecting to
    the Fortinet firewall while the SSH-based Cisco Router is connected. Anything else -
    including every external device - reports no conflict.
    """
    if device_id != CONFLICT_DEMO_DEVICE_ID:
        return ConnectionCheckOut(conflict=False, device_id=device_id)

    if get_external_device(device_id):
        return ConnectionCheckOut(conflict=False, device_id=device_id)

    cisco_rtr_connected = CONFLICT_DEMO_CONNECTED_DEVICE_ID in payload.connected_device_ids
    if not cisco_rtr_connected:
        try:
            rtr_device = db.query(Device).filter(Device.device_id == CONFLICT_DEMO_CONNECTED_DEVICE_ID).first()
            if rtr_device and rtr_device.is_connected:
                cisco_rtr_connected = True
        except Exception as err:
            logger.warning(f"Could not verify router connection state: {err}")

    if not cisco_rtr_connected:
        return ConnectionCheckOut(conflict=False, device_id=device_id)

    connected_label = _conflict_demo_label(db, CONFLICT_DEMO_CONNECTED_DEVICE_ID)
    recommended_label = _conflict_demo_label(db, CONFLICT_DEMO_RECOMMENDED_DEVICE_ID)
    settings = _conflicting_settings(db, CONFLICT_DEMO_CONNECTED_DEVICE_ID, device_id)

    logger.info(
        "Connection conflict: %s cannot be applied while %s is connected (%s).",
        device_id,
        CONFLICT_DEMO_CONNECTED_DEVICE_ID,
        ", ".join(s.setting for s in settings) or "transport settings",
    )

    return ConnectionCheckOut(
        conflict=True,
        device_id=device_id,
        message=(
            f"Applying changes conflicts with {connected_label}. "
            f"Continuing with {recommended_label} resolves this. "
            f"Do you want to choose {recommended_label}?"
        ),
        conflicting_settings=settings,
        connected_device_id=CONFLICT_DEMO_CONNECTED_DEVICE_ID,
        connected_device_label=connected_label,
        recommended_device_id=CONFLICT_DEMO_RECOMMENDED_DEVICE_ID,
        recommended_device_label=recommended_label,
        disconnect_notice=f"{connected_label} disconnected",
    )


@router.post("/devices/{device_id}/disconnect")
def disconnect_device(device_id: str, db: Session = Depends(get_db)):
    """Mark a standard device in PostgreSQL as is_connected=False when disconnected."""
    try:
        db_device = db.query(Device).filter(Device.device_id == device_id).first()
        if db_device:
            db_device.is_connected = False
            db.commit()
            logger.info(f"Updated PostgreSQL device '{device_id}' to is_connected=False (disconnected).")
            return {"success": True, "device_id": device_id, "is_connected": False}
        return {"success": True, "device_id": device_id, "is_connected": False, "message": "Device not found in DB"}
    except Exception as err:
        logger.error(f"Failed to update device '{device_id}' connection state: {err}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database update failed: {err}")


@router.get("/devices/{device_id}/exists")
def check_device_exists(device_id: str, db: Session = Depends(get_db)):
    """Check if a device already exists persistently in PostgreSQL."""
    try:
        exists = db.query(Device.device_id).filter(Device.device_id == device_id).first() is not None
        return {"exists": exists}
    except Exception as err:
        logger.warning(f"Database query failed during existence check: {err}")
        return {"exists": False}


@router.get("/devices/{device_id}", response_model=DeviceOut)
def get_device(device_id: str, db: Session = Depends(get_db)):
    external_device = get_external_device(device_id)
    if external_device:
        return DeviceOut(**external_device)

    try:
        device = db.query(Device).filter(Device.device_id == device_id).first()
    except Exception as db_err:
        logger.warning(f"Database query failed ({db_err}).")
        device = None
    if not device:
        if device_id in STANDARD_DEVICE_CATALOG:
            vendor, model, device_type = STANDARD_DEVICE_CATALOG[device_id]
            return DeviceOut(
                device_id=device_id,
                hostname=device_id,
                vendor=vendor,
                model=model,
                device_type=device_type,
                required_configuration={},
            )
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found in database.")
    return device


@router.post("/devices/{device_id}/collect-config", response_model=CollectionResponse)
def collect_device_configuration(device_id: str, db: Session = Depends(get_db)):
    """Retrieve device metadata from PostgreSQL, collect actual raw configuration via vendor collector,

    and temporarily store in Redis under a session key.
    """
    logger.info(f"Received configuration collection request for device_id: {device_id}")

    # External devices bypass PostgreSQL and the mock collectors entirely: their
    # configuration is pulled live off the simulated lab device over SSH via netmiko.
    external_device = get_external_device(device_id)
    if external_device:
        if not external_device.get("bound"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"External device '{device_id}' has not been matched to a nearby device yet. "
                    f"Run discovery and select the device to audit first."
                ),
            )
        try:
            raw_config = collect_external_configuration(external_device)
        except Exception as err:
            logger.exception(
                "Failed to collect configuration from external lab device %s: %s", device_id, err
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Connection or collection failure on external device '{device_id}': {err}",
            )

        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        ttl_seconds = 3600

        try:
            store_raw_configuration(
                session_id=session_id,
                device_id=external_device["device_id"],
                raw_config_data=raw_config.to_dict(),
                ttl_seconds=ttl_seconds,
            )
        except Exception as err:
            logger.exception(
                "Failed to persist external device configuration to Redis for session %s: %s",
                session_id,
                err,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Redis temporary session storage failure: {err}",
            )

        return CollectionResponse(
            success=True,
            session_id=session_id,
            device_id=external_device["device_id"],
            vendor=external_device["vendor"],
            collected_at=raw_config.collected_at,
            ttl_seconds=ttl_seconds,
            config_size_bytes=len(raw_config.raw_text.encode("utf-8")),
            # An OS host reports its address as `target` (it has no lab profile), a lab
            # network device as `lab_host`.
            message=(
                f"Live configuration collected over SSH from "
                f"{raw_config.metadata.get('lab_host') or raw_config.metadata.get('target')} "
                f"and stored under session {session_id}."
            ),
        )

    # 1. Retrieve device metadata from PostgreSQL
    device = None
    try:
        device = db.query(Device).filter(Device.device_id == device_id).first()
    except Exception as db_err:
        logger.warning(f"PostgreSQL connection/query failed ({db_err}). Falling back to mock device resolution.")

    if not device:
        # Fallback for the built-in standard devices when the DB is empty or unavailable
        if device_id in STANDARD_DEVICE_CATALOG:
            vendor, name, dev_type = STANDARD_DEVICE_CATALOG[device_id]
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

    # 2. Select collector to collect actual configuration from local application host
    vendor_lower = (getattr(device, "vendor", "") or "").lower()
    if any(k in vendor_lower for k in ("linux", "ubuntu", "debian", "rhel", "centos")):
        host_os_family = "linux"
    elif any(k in vendor_lower for k in ("win", "microsoft")):
        host_os_family = "windows"
    else:
        host_os_family = "windows" if sys.platform.startswith("win") else "linux"

    try:
        collector = get_os_collector(host_os_family)
    except Exception:
        collector = get_collector(device.vendor)

    # 3. Collect raw ACTUAL system configuration from local application host
    try:
        raw_config = collector.collect(device)

        sys_log_lines = []
        sys_log_lines.append("[PRAMAAN-SYSTEM] ===== APPLICATION HOST COLLECTION =====")
        sys_log_lines.append(f"[PRAMAAN-SYSTEM] Hostname: {platform.node()}")
        sys_log_lines.append(f"[PRAMAAN-SYSTEM] OS: {platform.system()}")
        sys_log_lines.append(f"[PRAMAAN-SYSTEM] OS Version: {platform.platform()}")
        sys_log_lines.append("[PRAMAAN-SYSTEM] Collection successful: true")
        sys_log_lines.append("[PRAMAAN-SYSTEM] Raw collected system configuration:")
        sys_log_lines.append(raw_config.raw_text)
        sys_log_lines.append("[PRAMAAN-SYSTEM] Extracted system fields:")
        try:
            doc = json.loads(raw_config.raw_text)
            sys_log_lines.append(json.dumps(doc.get("controls", []), indent=2, default=str))
        except Exception:
            sys_log_lines.append(json.dumps(raw_config.metadata, indent=2, default=str))
        sys_log_lines.append("[PRAMAAN-SYSTEM] ===== END SYSTEM COLLECTION =====")

        full_sys_log = "\n".join(sys_log_lines)
        logger.info(full_sys_log)
        sys.stdout.write(full_sys_log + "\n")
        sys.stdout.flush()
    except Exception as err:
        fail_log = f"[PRAMAAN-SYSTEM] COLLECTION FAILED\n[PRAMAAN-SYSTEM] Error: {err}"
        logger.exception(fail_log)
        sys.stdout.write(fail_log + "\n")
        sys.stdout.flush()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Connection or collection failure on application host: {str(err)}",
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
