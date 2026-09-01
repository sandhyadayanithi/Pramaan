import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db
from app.models import Device
from app.services.collectors.base import RawConfiguration
from app.services.collectors.cisco import CiscoCollector
from app.services.collectors.fortinet import FortinetCollector
from app.services.collectors.juniper import JuniperCollector
from app.services.collectors.factory import get_collector

# Set up SQLite test database
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_pramaan.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)


# Populate test devices into SQLite test database
db = TestingSessionLocal()
db.add(
    Device(
        device_id="R-CORE-01",
        hostname="R-CORE-01",
        vendor="Cisco IOS-XE",
        model="Cisco Router",
        device_type="Router",
        required_configuration={},
    )
)
db.commit()
db.close()


class MockDevice:
    def __init__(self, device_id: str, vendor: str, hostname: str = "test-host", model: str = "Test-Model"):
        self.device_id = device_id
        self.vendor = vendor
        self.hostname = hostname
        self.model = model


def test_cisco_collector():
    device = MockDevice(device_id="DEV-CISCO-01", vendor="Cisco IOS-XE")
    collector = CiscoCollector()
    raw_config = collector.collect(device)

    assert isinstance(raw_config, RawConfiguration)
    assert raw_config.device_id == "DEV-CISCO-01"
    assert raw_config.vendor == "Cisco IOS-XE"
    assert "version 17.3" in raw_config.raw_text
    assert "transport input telnet ssh" in raw_config.raw_text


def test_fortinet_collector():
    device = MockDevice(device_id="DEV-FORTI-01", vendor="Fortinet FortiOS")
    collector = FortinetCollector()
    raw_config = collector.collect(device)

    assert isinstance(raw_config, RawConfiguration)
    assert raw_config.device_id == "DEV-FORTI-01"
    assert "config system interface" in raw_config.raw_text
    assert "allowaccess ping https ssh" in raw_config.raw_text


def test_juniper_collector():
    device = MockDevice(device_id="DEV-JUNI-01", vendor="Juniper Junos")
    collector = JuniperCollector()
    raw_config = collector.collect(device)

    assert isinstance(raw_config, RawConfiguration)
    assert raw_config.device_id == "DEV-JUNI-01"
    assert "snmp {" in raw_config.raw_text
    assert 'community "private"' in raw_config.raw_text


def test_collector_factory_supported():
    cisco_col = get_collector("Cisco IOS-XE")
    assert isinstance(cisco_col, CiscoCollector)

    forti_col = get_collector("Fortinet")
    assert isinstance(forti_col, FortinetCollector)

    juni_col = get_collector("Juniper")
    assert isinstance(juni_col, JuniperCollector)


def test_collector_factory_unsupported():
    with pytest.raises(ValueError) as exc_info:
        get_collector("UnknownVendorX")
    assert "Unsupported device vendor" in str(exc_info.value)


@patch("app.routes.devices.store_raw_configuration")
def test_collect_config_endpoint_success(mock_store):
    mock_store.return_value = "sess_12345"

    response = client.post("/api/devices/R-CORE-01/collect-config")
    assert response.status_code == 200
    data = response.json()

    assert data["success"] is True
    assert data["device_id"] == "R-CORE-01"
    assert data["vendor"] == "Cisco IOS-XE"
    assert "session_id" in data
    assert data["ttl_seconds"] == 3600


def test_collect_config_endpoint_not_found():
    response = client.post("/api/devices/NON-EXISTENT-DEV/collect-config")
    assert response.status_code == 404
    assert "Device 'NON-EXISTENT-DEV' not found" in response.json()["detail"]


@patch("app.routes.devices.get_session_configuration")
def test_get_session_config_endpoint_success(mock_get_session):
    mock_get_session.return_value = {
        "session_id": "sess_12345",
        "device_id": "R-CORE-01",
        "raw_configuration": {"raw_text": "version 17.3"},
        "ttl_remaining_seconds": 3500,
    }

    response = client.get("/api/devices/session/sess_12345")
    assert response.status_code == 200
    data = response.json()

    assert data["session_id"] == "sess_12345"
    assert data["device_id"] == "R-CORE-01"
    assert data["raw_configuration"]["raw_text"] == "version 17.3"
    assert data["ttl_remaining_seconds"] == 3500


@patch("app.routes.devices.delete_session_configuration")
def test_delete_session_config_endpoint_success(mock_delete_session):
    mock_delete_session.return_value = True

    response = client.delete("/api/devices/session/sess_12345")
    assert response.status_code == 200
    data = response.json()

    assert data["success"] is True
    assert data["session_id"] == "sess_12345"
