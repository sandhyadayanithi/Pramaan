from pydantic import BaseModel, Field


class DeviceInput(BaseModel):
    device_id: str = Field(min_length=1)
    device_name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    standard_device: str = Field(min_length=1)


class DeviceCreated(BaseModel):
    success: bool
    message: str
    device_id: str