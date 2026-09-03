from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class DeviceInput(BaseModel):
    device_id: str = Field(min_length=1)
    device_name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    standard_device: str = Field(min_length=1)


class DiscoveredLabDevice(BaseModel):
    """One simulated lab device that was probed while looking for nearby hardware."""

    lab_key: str
    vendor: str
    model: str
    device_type: str
    host: str
    port: int = 22
    netmiko_device_type: str
    reachable: bool
    detected_hostname: Optional[str] = None
    identity: Optional[str] = None
    error: Optional[str] = None


class DeviceCreated(BaseModel):
    success: bool
    message: str
    device_id: str
    is_external: bool = False
    # Populated for external devices: the nearby-device scan performed at registration.
    discovered_devices: List[DiscoveredLabDevice] = []
    bound_lab_key: Optional[str] = None


class DiscoveryResponse(BaseModel):
    success: bool
    device_id: str
    message: str
    discovered_devices: List[DiscoveredLabDevice] = []
    bound_lab_key: Optional[str] = None


class DeviceBindInput(BaseModel):
    lab_key: str = Field(min_length=1)


class DeviceBase(BaseModel):
    device_id: str
    hostname: str
    vendor: str
    model: str
    device_type: str


class DeviceOut(DeviceBase):
    required_configuration: dict
    is_external: bool = False
    lab_key: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class DeviceListOut(DeviceBase):
    model_config = ConfigDict(from_attributes=True)
