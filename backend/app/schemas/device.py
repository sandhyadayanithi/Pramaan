from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ExternalConnectionInput(BaseModel):
    """Where to reach an external device, when the operator supplies it directly.

    Only ``host`` is required - it may be a LAN address of the machine running the
    simulated device, or ``127.0.0.1`` with the forwarded ``port`` when it is reached
    through an SSH tunnel. The netmiko driver and config command are derived from the
    vendor unless overridden here.
    """

    host: str = Field(min_length=1)
    port: int = Field(default=22, ge=1, le=65535)
    username: Optional[str] = None
    password: Optional[str] = None
    netmiko_device_type: Optional[str] = None
    command: Optional[str] = None
    model: Optional[str] = None
    device_type: Optional[str] = None


class DeviceInput(BaseModel):
    device_id: str = Field(min_length=1)
    device_name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    standard_device: str = Field(min_length=1)
    # External devices only: reach the device at this address instead of the built-in
    # lab addresses.
    connection: Optional[ExternalConnectionInput] = None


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
