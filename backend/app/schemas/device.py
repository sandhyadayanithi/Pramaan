from pydantic import BaseModel, ConfigDict, Field


class DeviceInput(BaseModel):
    device_id: str = Field(min_length=1)
    device_name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    standard_device: str = Field(min_length=1)


class DeviceCreated(BaseModel):
    success: bool
    message: str
    device_id: str


class DeviceBase(BaseModel):
    device_id: str
    hostname: str
    vendor: str
    model: str
    device_type: str


class DeviceOut(DeviceBase):
    required_configuration: dict
    model_config = ConfigDict(from_attributes=True)


class DeviceListOut(DeviceBase):
    model_config = ConfigDict(from_attributes=True)