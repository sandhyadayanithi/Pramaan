from datetime import datetime
from sqlalchemy import Column, String, Text, DateTime, JSON, Boolean
from sqlalchemy.dialects.postgresql import JSONB

from app.database import Base

# Dialect-agnostic JSON type: JSONB on PostgreSQL, JSON on SQLite
JSONType = JSON().with_variant(JSONB(), "postgresql")


class Device(Base):
    __tablename__ = "devices"

    device_id = Column(String, primary_key=True, index=True)
    hostname = Column(String, index=True)
    vendor = Column(String)
    model = Column(String)
    device_type = Column(String)
    required_configuration = Column(JSONType)
    is_connected = Column(Boolean, default=False)


class SecurityControl(Base):
    __tablename__ = "security_controls"

    control_id = Column(String, primary_key=True, index=True)
    canonical_name = Column(String, unique=True, index=True)
    description = Column(Text)
    category = Column(String)
    data_type = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
