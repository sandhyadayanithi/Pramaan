"""End-to-end coverage for the 'Configure external device' workflow.

Both netmiko and Redis are faked so the whole path - register, discover nearby devices,
bind, collect over SSH, normalize, accept/reject, PDF - runs without a live lab.
"""

import json
import sys
import types
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services import external_device_service as eds

SQLALCHEMY_DATABASE_URL = "sqlite:///./test_pramaan_external.db"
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


CISCO_SWITCH_CONFIG = """! Last configuration change at 04:12:00 UTC
version 15.2
service password-encryption
hostname LAB-SW-01
aaa new-model
ip ssh version 2
snmp-server community private RW
logging host 10.10.10.5
line vty 0 4
 transport input telnet ssh
 exec-timeout 30 0
end"""

FORTIGATE_CONFIG = """config system global
    set admintimeout 480
    set hostname "LAB-FGT-01"
end
config system interface
    edit "port1"
        set allowaccess ping https ssh
    next
end"""


class FakeRedis:
    """Minimal in-memory stand-in for the pieces of redis-py the app uses."""

    def __init__(self):
        self.store = {}

    def setex(self, key, ttl, value):
        self.store[key] = value
        return True

    def get(self, key):
        return self.store.get(key)

    def ttl(self, key):
        return 3600 if key in self.store else -2

    def delete(self, key):
        return 1 if self.store.pop(key, None) is not None else 0


class FakeConnection:
    """Stands in for a netmiko ``ConnectHandler`` against one lab device."""

    def __init__(self, prompt, outputs):
        self._prompt = prompt
        self._outputs = outputs
        self.disconnected = False

    def find_prompt(self):
        return f"{self._prompt}#"

    def send_command(self, command, **kwargs):
        return self._outputs.get(command, "")

    def disconnect(self):
        self.disconnected = True


def make_connect_handler(reachable_hosts):
    """Build a ConnectHandler that only answers for the given hosts."""

    def connect(**params):
        host = params["host"]
        if host not in reachable_hosts:
            raise OSError(f"TCP connection to device failed ({host})")
        return FakeConnection(*reachable_hosts[host])

    return connect


CISCO_SWITCH_HOST = "192.168.0.201"
FORTIGATE_HOST = "192.168.0.202"

SWITCH_NODE = ("LAB-SW-01", {"show version": "Cisco IOS Software, C3750E", "show running-config": CISCO_SWITCH_CONFIG})
FORTI_NODE = ("LAB-FGT-01", {"get system status": "Version: FortiGate-VM64 v7.4.1", "show full-configuration": FORTIGATE_CONFIG})


@pytest.fixture(autouse=True)
def fake_redis():
    fake = FakeRedis()
    with patch("app.services.redis_service.get_redis_client", return_value=fake), \
         patch("app.services.external_device_service.get_redis_client", return_value=fake):
        yield fake


@pytest.fixture
def only_switch_reachable():
    handler = make_connect_handler({CISCO_SWITCH_HOST: SWITCH_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        yield


@pytest.fixture
def only_fortigate_reachable():
    handler = make_connect_handler({FORTIGATE_HOST: FORTI_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        yield


# --------------------------------------------------------------------------- vendor resolution


@pytest.mark.parametrize(
    "vendor,expected",
    [
        ("Cisco ASA", ["cisco firewall"]),
        ("cisco switch", ["cisco switch"]),
        ("Fortinet", ["fortinet firewall"]),
        ("FortiGate", ["fortinet firewall"]),
        ("Cisco edge router", ["cisco router"]),
        ("Cisco", ["cisco router", "cisco switch", "cisco firewall"]),
    ],
)
def test_vendor_resolves_to_candidate_labs(vendor, expected):
    assert [p.lab_key for p in eds.candidate_lab_profiles(vendor)] == expected


def test_unsupported_vendor_is_rejected():
    with pytest.raises(ValueError, match="Unsupported external lab vendor"):
        eds.candidate_lab_profiles("Juniper")


# --------------------------------------------------------------------------- discovery


def test_ambiguous_vendor_discovers_the_one_device_that_answers(only_switch_reachable):
    response = client.post(
        "/api/devices",
        json={
            "device_id": "EXT-01",
            "device_name": "Lab access switch",
            "vendor": "Cisco",
            "standard_device": "External device",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["is_external"] is True
    # All three Cisco labs were probed; only the switch answered, so it is auto-bound.
    assert len(body["discovered_devices"]) == 3
    assert [d["lab_key"] for d in body["discovered_devices"] if d["reachable"]] == ["cisco switch"]
    assert body["bound_lab_key"] == "cisco switch"

    found = next(d for d in body["discovered_devices"] if d["reachable"])
    assert found["detected_hostname"] == "LAB-SW-01"
    assert found["host"] == CISCO_SWITCH_HOST
    assert "C3750E" in found["identity"]

    detail = client.get("/api/devices/EXT-01").json()
    assert detail["is_external"] is True
    assert detail["vendor"] == "Cisco IOS-XE"
    assert detail["device_type"] == "Switch"
    assert detail["lab_key"] == "cisco switch"


def test_discovery_reports_when_nothing_answers():
    handler = make_connect_handler({})
    with patch.object(eds, "_connect_handler", return_value=handler):
        body = client.post(
            "/api/devices",
            json={
                "device_id": "EXT-DOWN",
                "device_name": "Offline firewall",
                "vendor": "Fortinet",
                "standard_device": "External device",
            },
        ).json()

    assert body["bound_lab_key"] is None
    assert all(not d["reachable"] for d in body["discovered_devices"])
    assert "No nearby device answered" in body["message"]

    # Collection must refuse rather than invent a configuration.
    conflict = client.post("/api/devices/EXT-DOWN/collect-config")
    assert conflict.status_code == 409
    assert "not been matched" in conflict.json()["detail"]


def test_rescan_and_manual_bind(only_fortigate_reachable):
    client.post(
        "/api/devices",
        json={
            "device_id": "EXT-FW",
            "device_name": "Perimeter firewall",
            "vendor": "Fortinet",
            "standard_device": "External device",
        },
    )
    rescan = client.post("/api/devices/EXT-FW/discover").json()
    assert rescan["success"] is True
    assert rescan["bound_lab_key"] == "fortinet firewall"

    bound = client.post("/api/devices/EXT-FW/bind", json={"lab_key": "fortinet firewall"})
    assert bound.status_code == 200
    assert bound.json()["model"] == "FortiGate Firewall"

    # A lab device that does not match the declared vendor cannot be bound.
    mismatch = client.post("/api/devices/EXT-FW/bind", json={"lab_key": "cisco router"})
    assert mismatch.status_code == 422


def test_bind_unknown_device_is_404():
    assert client.post("/api/devices/NOPE/bind", json={"lab_key": "cisco router"}).status_code == 404


# --------------------------------------------------------------------------- collection


def test_collect_config_pulls_live_configuration_over_ssh(only_switch_reachable):
    client.post(
        "/api/devices",
        json={
            "device_id": "EXT-02",
            "device_name": "Lab access switch",
            "vendor": "Cisco switch",
            "standard_device": "External device",
        },
    )

    collect = client.post("/api/devices/EXT-02/collect-config")
    assert collect.status_code == 200, collect.text
    session_id = collect.json()["session_id"]
    assert collect.json()["vendor"] == "Cisco IOS-XE"

    stored = client.get(f"/api/devices/session/{session_id}").json()
    raw = stored["raw_configuration"]
    assert raw["raw_text"] == CISCO_SWITCH_CONFIG
    assert raw["metadata"]["collection_method"] == "NETMIKO_SSH"
    assert raw["metadata"]["command"] == "show running-config"
    assert raw["metadata"]["hostname"] == "LAB-SW-01"


def test_collect_config_surfaces_ssh_failure(only_switch_reachable):
    client.post(
        "/api/devices",
        json={
            "device_id": "EXT-03",
            "device_name": "Lab access switch",
            "vendor": "Cisco switch",
            "standard_device": "External device",
        },
    )

    def boom(**params):
        raise OSError("Authentication to device failed")

    with patch.object(eds, "_connect_handler", return_value=boom):
        failure = client.post("/api/devices/EXT-03/collect-config")

    assert failure.status_code == 502
    assert "Authentication to device failed" in failure.json()["detail"]


# --------------------------------------------------------------------------- shared audit pipeline


def test_external_device_runs_the_same_normalize_pipeline(only_fortigate_reachable):
    client.post(
        "/api/devices",
        json={
            "device_id": "EXT-FGT",
            "device_name": "Perimeter firewall",
            "vendor": "Fortinet",
            "standard_device": "External device",
        },
    )
    session_id = client.post("/api/devices/EXT-FGT/collect-config").json()["session_id"]

    normalized = client.post("/api/audit/EXT-FGT/normalize", json={"session_id": session_id})
    assert normalized.status_code == 200, normalized.text
    body = normalized.json()

    assert body["device_id"] == "EXT-FGT"
    # Settings were extracted from the configuration that came off the device, not a mock.
    source_fields = {c["source_field"] for c in body["normalized_configuration"]}
    assert "interface allowaccess" in source_fields
    assert "set admintimeout" in source_fields
    assert body["findings"], "the accept/reject workflow needs findings"
    assert all(f["resourceName"] == "EXT-FGT" for f in body["findings"])


def test_external_device_report_generates_a_pdf(only_switch_reachable):
    client.post(
        "/api/devices",
        json={
            "device_id": "EXT-RPT",
            "device_name": "Lab access switch",
            "vendor": "Cisco switch",
            "standard_device": "External device",
        },
    )
    session_id = client.post("/api/devices/EXT-RPT/collect-config").json()["session_id"]
    findings = client.post("/api/audit/EXT-RPT/normalize", json={"session_id": session_id}).json()["findings"]

    payload = {
        "device_id": "EXT-RPT",
        "total_controls": len(findings),
        "passed": 0,
        "contradictions": len(findings),
        "findings": findings,
        "decisions": {f["id"]: "accept" for f in findings},
    }
    report = client.post("/api/audit/EXT-RPT/report", json=payload)
    assert report.status_code == 200, report.text
    assert report.headers["content-type"] == "application/pdf"
    assert report.content.startswith(b"%PDF")

    # A rejected finding must block the report, exactly as for a standard device.
    payload["decisions"] = {f["id"]: "reject" for f in findings}
    assert client.post("/api/audit/EXT-RPT/report", json=payload).status_code == 400


def test_standard_device_workflow_is_unchanged():
    """The dropdown workflow must not be affected by external-device support."""
    created = client.post(
        "/api/devices",
        json={
            "device_id": "R-CORE-01",
            "device_name": "Core router",
            "vendor": "Cisco IOS-XE",
            "standard_device": "Cisco Router",
        },
    ).json()
    assert created["is_external"] is False
    assert created["discovered_devices"] == []
    assert created["message"] == "Core router is ready for auditing."

    collect = client.post("/api/devices/R-CORE-01/collect-config").json()
    session_id = collect["session_id"]
    stored = client.get(f"/api/devices/session/{session_id}").json()
    # Still the vendor collector's snapshot, not an SSH pull.
    assert stored["raw_configuration"]["metadata"]["collection_method"] == "SSH_CLI_MOCK"

    normalized = client.post("/api/audit/R-CORE-01/normalize", json={"session_id": session_id})
    assert normalized.status_code == 200
    assert normalized.json()["findings"]


# --------------------------------------------------------------------------- direct connection


TUNNELLED_HOST = "127.0.0.1"
TUNNELLED_PORT = 2201


@pytest.mark.parametrize(
    "vendor,netmiko_type,command",
    [
        ("Cisco IOS-XE", "cisco_ios", "show running-config"),
        ("Cisco ASA", "cisco_asa", "show running-config"),
        ("FortiGate", "fortinet", "show full-configuration"),
        ("Juniper Junos", "juniper_junos", "show configuration"),
        # A vendor with no built-in lab still gets a usable default driver.
        ("Something else", "cisco_ios", "show running-config"),
    ],
)
def test_direct_vendor_defaults(vendor, netmiko_type, command):
    profile = eds.direct_lab_profile(vendor, {"host": TUNNELLED_HOST})
    assert profile.netmiko_device_type == netmiko_type
    assert profile.command == command
    assert profile.lab_key == eds.DIRECT_LAB_KEY


def test_direct_connection_requires_a_host():
    with pytest.raises(ValueError, match="host or IP address is required"):
        eds.direct_lab_profile("Cisco", {"host": "  "})


def _register_direct(device_id, vendor="Cisco switch", host=TUNNELLED_HOST, port=TUNNELLED_PORT):
    return client.post(
        "/api/devices",
        json={
            "device_id": device_id,
            "device_name": "Nearby simulated switch",
            "vendor": vendor,
            "standard_device": "External device",
            "connection": {"host": host, "port": port, "username": "admin", "password": "PramaanTest123"},
        },
    )


def test_direct_connection_only_probes_the_supplied_address():
    """An operator-supplied address replaces the built-in lab addresses entirely."""
    handler = make_connect_handler({TUNNELLED_HOST: SWITCH_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        body = _register_direct("EXT-DIRECT").json()

    assert body["is_external"] is True
    # Exactly one candidate - not the three Cisco lab addresses.
    assert [d["lab_key"] for d in body["discovered_devices"]] == [eds.DIRECT_LAB_KEY]
    found = body["discovered_devices"][0]
    assert (found["host"], found["port"]) == (TUNNELLED_HOST, TUNNELLED_PORT)
    assert found["reachable"] is True
    assert found["detected_hostname"] == "LAB-SW-01"
    assert body["bound_lab_key"] == eds.DIRECT_LAB_KEY


def test_direct_connection_collects_the_live_configuration():
    handler = make_connect_handler({TUNNELLED_HOST: SWITCH_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        _register_direct("EXT-DIRECT-2")
        collect = client.post("/api/devices/EXT-DIRECT-2/collect-config")

    assert collect.status_code == 200, collect.text
    stored = client.get(f"/api/devices/session/{collect.json()['session_id']}").json()
    raw = stored["raw_configuration"]
    assert raw["raw_text"] == CISCO_SWITCH_CONFIG
    assert raw["metadata"]["collection_method"] == "NETMIKO_SSH"
    assert raw["metadata"]["lab_host"] == TUNNELLED_HOST


def test_direct_connection_rescan_and_bind_survive_across_requests():
    """The hand-entered profile is not in the built-in table, so it travels with the device."""
    handler = make_connect_handler({TUNNELLED_HOST: SWITCH_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        _register_direct("EXT-DIRECT-3")
        rescan = client.post("/api/devices/EXT-DIRECT-3/discover").json()
        assert rescan["success"] is True

        bound = client.post("/api/devices/EXT-DIRECT-3/bind", json={"lab_key": eds.DIRECT_LAB_KEY})
        assert bound.status_code == 200, bound.text
        assert bound.json()["lab_key"] == eds.DIRECT_LAB_KEY


def test_direct_connection_accepts_a_vendor_with_no_built_in_lab():
    handler = make_connect_handler({TUNNELLED_HOST: SWITCH_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        created = _register_direct("EXT-DIRECT-4", vendor="Juniper")
    assert created.status_code == 201, created.text
    assert created.json()["bound_lab_key"] == eds.DIRECT_LAB_KEY


def test_external_workflow_runs_with_redis_down():
    """Neither PostgreSQL nor Redis may be required by the external device workflow."""
    handler = make_connect_handler({TUNNELLED_HOST: SWITCH_NODE})
    with patch("app.services.external_device_service.get_redis_client", return_value=None), \
         patch("app.services.redis_service.get_redis_client", return_value=None), \
         patch.object(eds, "_connect_handler", return_value=handler):
        created = _register_direct("EXT-NOREDIS")
        assert created.status_code == 201, created.text
        assert created.json()["bound_lab_key"] == eds.DIRECT_LAB_KEY

        detail = client.get("/api/devices/EXT-NOREDIS").json()
        assert detail["is_external"] is True

        collect = client.post("/api/devices/EXT-NOREDIS/collect-config")
        assert collect.status_code == 200, collect.text
        session_id = collect.json()["session_id"]

        stored = client.get(f"/api/devices/session/{session_id}").json()
        assert stored["raw_configuration"]["raw_text"] == CISCO_SWITCH_CONFIG


# --------------------------------------------------------------------------- database outage


class BrokenSession:
    """A DB session whose queries fail, standing in for an unreachable PostgreSQL."""

    def query(self, *args, **kwargs):
        raise RuntimeError("could not connect to server: Connection refused")

    def close(self):
        pass


@pytest.fixture
def postgres_down():
    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        yield
    finally:
        app.dependency_overrides[get_db] = override_get_db


def test_device_list_falls_back_to_the_catalog_when_postgres_is_down(postgres_down):
    """The landing page must still load - previously this returned 500 Failed to fetch."""
    response = client.get("/api/devices")
    assert response.status_code == 200, response.text
    assert {d["device_id"] for d in response.json()} == {"R-CORE-01", "FW-PROD-02", "SW-DIST-04"}


def test_external_device_is_readable_while_postgres_is_down(postgres_down):
    handler = make_connect_handler({TUNNELLED_HOST: SWITCH_NODE})
    with patch.object(eds, "_connect_handler", return_value=handler):
        _register_direct("EXT-NODB")
        collect = client.post("/api/devices/EXT-NODB/collect-config")

    assert client.get("/api/devices/EXT-NODB").json()["is_external"] is True
    assert collect.status_code == 200, collect.text
