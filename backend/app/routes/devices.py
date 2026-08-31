from fastapi import APIRouter

from app.schemas.device import DeviceCreated, DeviceInput

router = APIRouter(tags=["devices"])


@router.post("/devices", response_model=DeviceCreated, status_code=201)
def create_device(device: DeviceInput) -> DeviceCreated:
    return DeviceCreated(
        success=True,
        message=f"{device.device_name} is ready for auditing.",
        device_id=device.device_id,
    )