from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas.device import DeviceCreated, DeviceInput, DeviceOut, DeviceListOut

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
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return device