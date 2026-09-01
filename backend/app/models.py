from sqlalchemy import Column, String, JSON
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
