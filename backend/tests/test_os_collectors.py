"""Tests for the Linux and Windows collectors.

The collectors are exercised against canned host output so the assertions are about the
*retrieval* logic: that a real value is read from the command the OS actually offers,
that an unreadable control stays unknown, and that nothing is ever copied out of the
device's required configuration.
"""

import json

import pytest
from unittest.mock import patch

from app.services import compliance_service
from app.services.collectors import os_evidence
from app.services.collectors.factory import get_collector, get_os_collector
from app.services.collectors.linux import LinuxCollector
from app.services.collectors.os_runner import CommandResult, CommandRunner
from app.services.collectors.windows import WindowsCollector


class FakeRunner(CommandRunner):
    """A host that answers the commands in ``responses`` and nothing else.

    Unmatched commands exit 127 - "command not found" - which is exactly how a real host
    replies when a tool is absent, so the unknown paths get exercised for free.
    """

    def __init__(self, os_family, responses, identity="canned-host"):
        super().__init__(target="canned-host")
        self.transport = "FAKE"
        self.os_family = os_family
        self.responses = responses
        self._identity = identity
        self.commands = []

    @property
    def identity_command(self):
        return "identify"

    def run(self, command):
        self.commands.append(command)
        if command == "identify":
            return CommandResult(command=command, stdout=self._identity, exit_code=0)
        for needle, output in self.responses:
            if needle in command:
                if output is None:
                    return CommandResult(command=command, stdout="", exit_code=1)
                return CommandResult(command=command, stdout=output, exit_code=0)
        return CommandResult(command=command, stdout="", stderr="not found", exit_code=127)


# --------------------------------------------------------------------------- linux host

LINUX_SSHD_EFFECTIVE = """
port 22
permitrootlogin no
clientaliveinterval 300
clientalivecountmax 2
allowgroups ssh-admins
authenticationmethods publickey,keyboard-interactive
listenaddress 10.20.0.5
"""

LINUX_RESPONSES = [
    ("command -v systemctl", "/usr/bin/systemctl"),
    ("systemctl is-active ssh sshd ssh.socket", "active\ninactive\ninactive"),
    ("sshd -T", LINUX_SSHD_EFFECTIVE),
    ("ssh -V", "OpenSSH_8.9p1 Ubuntu-3ubuntu0.4, OpenSSL 3.0.2"),
    ("systemctl is-active telnet.socket", "inactive\ninactive\ninactive\ninactive\ninactive"),
    ("ss -H -lntu", "tcp LISTEN 0 128 10.20.0.5:22 0.0.0.0:*\ntcp LISTEN 0 128 0.0.0.0:443 0.0.0.0:*"),
    ("cat /etc/pam.d/sshd", "auth required pam_sss.so\nauth required pam_google_authenticator.so"),
    ("cat /etc/security/pwquality.conf", "minlen = 14\nminclass = 4\ndcredit = -1"),
    ("cat /etc/hosts.allow", "sshd: 10.20.0.0/24\n"),
    ("ufw status verbose", "Status: active\nDefault: deny (incoming), allow (outgoing)\n22/tcp ALLOW In 10.20.0.0/24"),
    ("net.ipv4.conf.all.proxy_arp", "0"),
    ("net.ipv4.conf.all.accept_source_route", "0"),
    ("net.ipv4.conf.all.accept_redirects", "1"),
    ("ip -o link show", "1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536\n2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500\n3: eth1: <BROADCAST,MULTICAST,UP> mtu 1500"),
    ("ip -o addr show", "2: eth0    inet 10.20.0.5/24 scope global eth0"),
    ("systemctl is-active rsyslog", "active\ninactive\nactive\ninactive"),
    ("cat /etc/rsyslog.conf", "*.* @@log-collector.internal:6514"),
    ("systemctl is-active auditd", "active"),
    ("auditctl -l", "-w /etc/passwd -p wa -k identity"),
    ("timedatectl show -p NTP", "yes"),
    ("cat /etc/chrony/chrony.conf", "server time.internal iburst key 1\nkeyfile /etc/chrony/chrony.keys"),
    ("systemctl is-active unattended-upgrades", "active\ninactive\ninactive\ninactive"),
    ("systemctl is-active snmpd", "inactive"),
    ("systemctl is-active lldpd", "inactive\ninactive\ninactive"),
]


class LinuxDevice:
    device_id = "LNX-01"
    hostname = "app-server-01"
    vendor = "Ubuntu Linux"
    model = "Ubuntu 22.04 LTS"
    device_type = "Server"
    # Deliberately the opposite of the canned host for several controls, so a collector
    # that echoed the policy instead of reading the host would be caught.
    required_configuration = {
        "ssh_enabled": True,
        "telnet_enabled": False,
        "icmp_redirects_enabled": False,
        "password_min_length": 12,
        "root_login_via_ssh": False,
        "snmp_enabled": True,
        "utm_logging_enabled": True,
        "admin_idle_timeout_minutes": 10,
    }


def collect_with(collector, os_family, responses, device):
    runner = FakeRunner(os_family, responses)
    with patch("app.services.collectors.os_collector.build_runner", return_value=runner):
        raw = collector.collect(device)
    return json.loads(raw.raw_text), raw, runner


def controls_of(document):
    return {control["canonical_name"]: control for control in document["controls"]}


def test_linux_collector_reads_real_values_off_the_host():
    document, raw, _runner = collect_with(LinuxCollector(), "linux", LINUX_RESPONSES, LinuxDevice())
    controls = controls_of(document)

    assert document["pramaan_evidence"] == os_evidence.EVIDENCE_SCHEMA
    assert document["os_family"] == "linux"
    assert raw.metadata["collection_method"] == "FAKE"

    # Values, and the command each came from.
    assert controls["SSH_ENABLED"]["value"] is True
    assert controls["SSH_ENABLED"]["source_field"] == "systemctl is-active ssh sshd ssh.socket"
    assert controls["TELNET_ENABLED"]["value"] is False
    assert controls["SSH_VERSION"]["value"] == 2
    assert controls["ROOT_LOGIN_VIA_SSH"]["value"] is False
    assert controls["PASSWORD_MIN_LENGTH"]["value"] == 14
    assert controls["PASSWORD_MIN_LENGTH"]["source_field"].startswith("/etc/security/pwquality.conf")
    assert controls["STRONG_PASSWORD_POLICY"]["value"] is True
    # ClientAliveInterval 300 x ClientAliveCountMax 2 = 10 minutes.
    assert controls["ADMIN_IDLE_TIMEOUT"]["value"] == 10
    assert controls["MFA_ENABLED"]["value"] is True
    assert controls["AAA_ENABLED"]["value"] is True
    assert controls["MANAGEMENT_ACCESS_RESTRICTED"]["value"] is True
    assert controls["TRUSTED_HOSTS_CONFIGURED"]["value"] is True
    assert controls["FIREWALL_ENABLED"]["value"] is True
    assert controls["DEFAULT_DENY_POLICY"]["value"] is True
    assert controls["HTTPS_MANAGEMENT_ENABLED"]["value"] is True
    assert controls["HTTP_MANAGEMENT_ENABLED"]["value"] is False
    assert controls["PROXY_ARP_ENABLED"]["value"] is False
    assert controls["IP_SOURCE_ROUTING_ENABLED"]["value"] is False
    assert controls["ICMP_REDIRECTS_ENABLED"]["value"] is True
    # eth1 is up with no address; eth0 is in use and lo is ignored.
    assert controls["UNUSED_INTERFACES_DISABLED"]["value"] is False
    assert "eth1" in controls["UNUSED_INTERFACES_DISABLED"]["note"]
    assert controls["LOGGING_ENABLED"]["value"] is True
    assert controls["REMOTE_SYSLOG_ENABLED"]["value"] is True
    assert controls["CONFIGURATION_CHANGE_LOGGING"]["value"] is True
    assert controls["NTP_ENABLED"]["value"] is True
    assert controls["NTP_AUTHENTICATION_ENABLED"]["value"] is True
    assert controls["FIRMWARE_AUTO_UPDATE_ENABLED"]["value"] is True
    assert controls["SNMP_ENABLED"]["value"] is False
    assert controls["CDP_ENABLED"]["value"] is False


def test_linux_collector_reports_unknown_rather_than_guessing():
    document = collect_with(LinuxCollector(), "linux", LINUX_RESPONSES, LinuxDevice())[0]
    controls = controls_of(document)

    # No UTM engine and no administrative web console exist on a Linux host.
    for name in ("UTM_LOGGING_ENABLED", "ADMIN_HTTPS_REDIRECT"):
        assert controls[name]["value"] is None
        assert controls[name]["found"] is False
        assert controls[name]["note"]

    assert document["controls_determined"] + document["controls_unknown"] == document["controls_total"]


def test_linux_collector_reports_unknown_when_the_host_answers_nothing():
    document = collect_with(LinuxCollector(), "linux", [], LinuxDevice())[0]

    assert document["controls_determined"] == 0
    assert all(control["value"] is None and control["note"] for control in document["controls"])


def test_required_values_are_never_copied_into_actual_values():
    """The policy demands values the canned host does not have; evidence must disagree."""
    document = collect_with(LinuxCollector(), "linux", LINUX_RESPONSES, LinuxDevice())[0]
    controls = controls_of(document)

    # Required snmp_enabled=True, host is not running snmpd.
    assert LinuxDevice.required_configuration["snmp_enabled"] is True
    assert controls["SNMP_ENABLED"]["value"] is False
    # Required icmp_redirects_enabled=False, host accepts them.
    assert controls["ICMP_REDIRECTS_ENABLED"]["value"] is True
    # Required password_min_length=12, host enforces 14.
    assert controls["PASSWORD_MIN_LENGTH"]["value"] == 14
    # Required utm_logging_enabled=True, and it cannot be determined at all.
    assert controls["UTM_LOGGING_ENABLED"]["value"] is None


def test_controls_the_policy_requires_but_the_os_cannot_probe_are_reported_unknown():
    class DeviceWithExoticPolicy(LinuxDevice):
        required_configuration = {"vendor_specific_widget_enabled": True}

    document = collect_with(LinuxCollector(), "linux", LINUX_RESPONSES, DeviceWithExoticPolicy())[0]
    exotic = controls_of(document)["vendor_specific_widget_enabled"]

    assert exotic["value"] is None
    assert "no linux probe exists" in exotic["note"]


# --------------------------------------------------------------------------- windows host

WINDOWS_RESPONSES = [
    ("Get-Service -Name 'sshd'", "Running"),
    (r"$env:ProgramData\ssh\sshd_config", "PermitRootLogin no\nPasswordAuthentication no"),
    ("Get-Service -Name 'TlntSvr'", "__ABSENT__"),
    ("Get-NetTCPConnection -State Listen", "22,443,3389,5986"),
    ("PartOfDomain", "True"),
    ("ScForceOption", "1"),
    ("secedit /export", "[System Access]\nMinimumPasswordLength = 14\nPasswordComplexity = 1\n"),
    ("InactivityTimeoutSecs", "900"),
    ("TrustedHosts", "10.20.0.0/24"),
    ("Get-NetFirewallRule -Enabled True -Direction Inbound", "12"),
    ("Get-NetFirewallProfile", "Domain|True|Block\nPrivate|True|Block\nPublic|True|Block"),
    ("Get-NetFirewallRule -Enabled True -ErrorAction", "148"),
    ("ms_lldp", "0"),
    ("DisableIPSourceRouting", "2"),
    ("EnableICMPRedirect", "0"),
    ("Get-NetAdapter -ErrorAction", "Ethernet|Up\nEthernet 2|Disabled"),
    ("Get-Service -Name 'EventLog'", "Running"),
    ("SubscriptionManager", "Server=http://wef.internal:5985/wsman/SubscriptionManager/WEC"),
    ("Get-Service -Name 'W32Time'", "Running"),
    ("w32tm /query /status", "Leap Indicator: 0(no warning)\nSource: dc01.internal"),
    (r"W32Time\Parameters", "NT5DS"),
    ("NoAutoUpdate", "0"),
    ("Get-Service -Name 'SNMP'", "__ABSENT__"),
]


class WindowsDevice:
    device_id = "WIN-01"
    hostname = "file-server-01"
    vendor = "Windows Server 2022"
    model = "Windows Server"
    device_type = "Server"
    required_configuration = {
        "ssh_enabled": True,
        "telnet_enabled": False,
        "password_min_length": 12,
        "snmp_enabled": False,
        "proxy_arp_enabled": False,
    }


def test_windows_collector_reads_real_values_off_the_host():
    document = collect_with(WindowsCollector(), "windows", WINDOWS_RESPONSES, WindowsDevice())[0]
    controls = controls_of(document)

    assert document["os_family"] == "windows"
    assert controls["SSH_ENABLED"]["value"] is True
    assert controls["TELNET_ENABLED"]["value"] is False
    assert controls["ROOT_LOGIN_VIA_SSH"]["value"] is False
    assert controls["AAA_ENABLED"]["value"] is True
    assert controls["MFA_ENABLED"]["value"] is True
    assert controls["PASSWORD_MIN_LENGTH"]["value"] == 14
    assert controls["STRONG_PASSWORD_POLICY"]["value"] is True
    assert controls["ADMIN_IDLE_TIMEOUT"]["value"] == 15
    assert controls["MANAGEMENT_ACCESS_RESTRICTED"]["value"] is True
    assert controls["TRUSTED_HOSTS_CONFIGURED"]["value"] is True
    assert controls["FIREWALL_ENABLED"]["value"] is True
    assert controls["DEFAULT_DENY_POLICY"]["value"] is True
    assert controls["FIREWALL_FILTER_ENABLED"]["value"] is True
    assert controls["HTTPS_MANAGEMENT_ENABLED"]["value"] is True
    assert controls["HTTP_MANAGEMENT_ENABLED"]["value"] is False
    assert controls["IP_SOURCE_ROUTING_ENABLED"]["value"] is False
    assert controls["ICMP_REDIRECTS_ENABLED"]["value"] is False
    assert controls["UNUSED_INTERFACES_DISABLED"]["value"] is True
    assert controls["LOGGING_ENABLED"]["value"] is True
    assert controls["REMOTE_SYSLOG_ENABLED"]["value"] is True
    assert controls["NTP_ENABLED"]["value"] is True
    assert controls["NTP_AUTHENTICATION_ENABLED"]["value"] is True
    assert controls["FIRMWARE_AUTO_UPDATE_ENABLED"]["value"] is True
    assert controls["SNMP_ENABLED"]["value"] is False
    assert controls["CDP_ENABLED"]["value"] is False


def test_windows_collector_reports_unknown_for_what_windows_cannot_answer():
    document = collect_with(WindowsCollector(), "windows", WINDOWS_RESPONSES, WindowsDevice())[0]
    controls = controls_of(document)

    # auditpol was not answered by the canned host, and Windows has no proxy-ARP setting.
    for name in ("CONFIGURATION_CHANGE_LOGGING", "PROXY_ARP_ENABLED", "UTM_LOGGING_ENABLED"):
        assert controls[name]["value"] is None, name
        assert controls[name]["note"], name


def test_windows_probe_failure_does_not_lose_the_other_controls():
    responses = list(WINDOWS_RESPONSES)

    class ExplodingRunner(FakeRunner):
        def run(self, command):
            if "Get-NetFirewallProfile" in command:
                raise RuntimeError("WinRM channel reset")
            return super().run(command)

    runner = ExplodingRunner("windows", responses)
    with patch("app.services.collectors.os_collector.build_runner", return_value=runner):
        document = json.loads(WindowsCollector().collect(WindowsDevice()).raw_text)

    controls = controls_of(document)
    assert controls["FIREWALL_ENABLED"]["value"] is None
    assert "WinRM channel reset" in controls["FIREWALL_ENABLED"]["note"]
    assert controls["SSH_ENABLED"]["value"] is True


# --------------------------------------------------------------------------- normalization

def test_evidence_normalizes_onto_the_policy_control_names():
    document = collect_with(LinuxCollector(), "linux", LINUX_RESPONSES, LinuxDevice())[0]
    normalized = os_evidence.normalize_os_evidence(document, LinuxDevice.required_configuration)
    by_name = {control.canonical_name: control for control in normalized}

    # The policy spells these lower_snake, and one of them by a different name entirely.
    assert by_name["ssh_enabled"].actual_value is True
    assert by_name["ssh_enabled"].required_value is True
    assert by_name["admin_idle_timeout_minutes"].actual_value == 10
    assert by_name["snmp_enabled"].actual_value is False
    assert by_name["snmp_enabled"].found is True

    # Unknowns arrive as not-found so the compliance engine marks them UNVERIFIED.
    assert by_name["utm_logging_enabled"].actual_value is None
    assert by_name["utm_logging_enabled"].found is False

    # Controls outside the policy keep their canonical name.
    assert "CDP_ENABLED" in by_name


def test_compliance_engine_consumes_the_evidence_unchanged():
    document = collect_with(LinuxCollector(), "linux", LINUX_RESPONSES, LinuxDevice())[0]
    normalized = os_evidence.normalize_os_evidence(document, LinuxDevice.required_configuration)

    result = compliance_service.evaluate_compliance(
        device_id="LNX-01",
        required_config=LinuxDevice.required_configuration,
        normalized_config=[control.model_dump() for control in normalized],
    )

    findings = {finding.canonical_name: finding for finding in result.findings}

    # snmp_enabled: required True, host says False -> a real contradiction with a value.
    assert findings["snmp_enabled"].status == "CONTRADICTION"
    assert findings["snmp_enabled"].actual_value is False
    assert findings["snmp_enabled"].required_value is True

    # icmp_redirects_enabled: required False, host accepts them.
    assert findings["icmp_redirects_enabled"].status == "CONTRADICTION"
    assert findings["icmp_redirects_enabled"].actual_value is True

    # utm_logging_enabled cannot be determined on Linux -> unverified, not fabricated.
    assert findings["utm_logging_enabled"].status == "UNVERIFIED"
    assert findings["utm_logging_enabled"].actual_value is None
    assert findings["utm_logging_enabled"].required_value is True

    # ssh_enabled and admin_idle_timeout_minutes match the policy, so they have status PASSED.
    assert findings["ssh_enabled"].status in ("PASS", "PASSED")
    assert findings["admin_idle_timeout_minutes"].status in ("PASS", "PASSED")
    assert result.passed == 5
    assert result.audit_status == "INCOMPATIBLE"


def test_vendor_configurations_are_not_mistaken_for_os_evidence():
    """The OS branch must be invisible to the network-device path."""
    assert os_evidence.parse_document("version 17.3\nline vty 0 15\n transport input telnet ssh") is None
    assert os_evidence.parse_document('{"some": "other json"}') is None
    assert os_evidence.parse_document("") is None


# --------------------------------------------------------------------------- factory

@pytest.mark.parametrize(
    "vendor,expected",
    [
        ("Ubuntu 22.04 LTS", "LinuxCollector"),
        ("Debian 12", "LinuxCollector"),
        ("RHEL 9", "LinuxCollector"),
        ("Windows Server 2022", "WindowsCollector"),
        ("Microsoft Windows 11", "WindowsCollector"),
        # Existing vendor support is untouched.
        ("Cisco IOS-XE", "CiscoCollector"),
        ("Fortinet FortiOS", "FortinetCollector"),
        ("Juniper Junos", "JuniperCollector"),
    ],
)
def test_factory_resolves_os_and_vendor_collectors(vendor, expected):
    assert type(get_collector(vendor)).__name__ == expected


def test_os_family_factory():
    assert type(get_os_collector("linux")).__name__ == "LinuxCollector"
    assert type(get_os_collector("Windows")).__name__ == "WindowsCollector"
    with pytest.raises(ValueError, match="Unsupported operating system family"):
        get_os_collector("plan9")


# --------------------------------------------------------------------------- end to end

@pytest.fixture
def os_device_client():
    """A TestClient backed by a SQLite database holding one Linux device."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base, get_db
    from app.main import app
    from app.models import Device

    engine = create_engine(
        "sqlite:///./test_pramaan_os.db", connect_args={"check_same_thread": False}
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    session = session_factory()
    session.add(
        Device(
            device_id="LNX-E2E",
            hostname="app-server-01",
            vendor="Ubuntu Linux",
            model="Ubuntu 22.04 LTS",
            device_type="Server",
            required_configuration=LinuxDevice.required_configuration,
        )
    )
    session.commit()
    session.close()

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous


def test_linux_device_runs_the_whole_audit_pipeline(os_device_client):
    """collect-config -> normalize -> compliance, with real values at every step."""
    runner = FakeRunner("linux", LINUX_RESPONSES)
    with patch("app.services.collectors.os_collector.build_runner", return_value=runner):
        collected = os_device_client.post("/api/devices/LNX-E2E/collect-config")
    assert collected.status_code == 200, collected.text
    session_id = collected.json()["session_id"]

    normalized = os_device_client.post(
        "/api/audit/LNX-E2E/normalize", json={"session_id": session_id}
    )
    assert normalized.status_code == 200, normalized.text
    body = normalized.json()

    # The OS path skips the network-CLI pattern findings, so the compliance engine runs.
    assert body["findings"] == []

    controls = {control["canonical_name"]: control for control in body["normalized_configuration"]}
    assert controls["ssh_enabled"]["actual_value"] is True
    assert controls["ssh_enabled"]["required_value"] is True
    assert controls["ssh_enabled"]["found"] is True
    assert controls["password_min_length"]["actual_value"] == 14
    assert controls["admin_idle_timeout_minutes"]["actual_value"] == 10
    assert controls["snmp_enabled"]["actual_value"] is False
    assert controls["utm_logging_enabled"]["actual_value"] is None
    assert controls["utm_logging_enabled"]["found"] is False
    # Every determined control names the command or file it was read from.
    assert controls["ssh_enabled"]["source_field"]

    compliance = os_device_client.post(
        "/api/audit/LNX-E2E/compliance",
        json={"normalized_configuration": body["normalized_configuration"]},
    )
    assert compliance.status_code == 200, compliance.text
    result = compliance.json()

    findings = {finding["canonical_name"]: finding for finding in result["findings"]}
    assert findings["snmp_enabled"]["status"] == "CONTRADICTION"
    assert findings["snmp_enabled"]["actual_value"] is False
    assert findings["utm_logging_enabled"]["status"] == "UNVERIFIED"
    assert result["unverified"] == 1
    assert result["passed"] == 5


def test_global_compliance_engine_evaluation():
    """Verify general comparison logic for timeouts, booleans, min/max limits, strings, and missing values."""
    req_config = {
        "ADMIN_IDLE_TIMEOUT": 10,
        "TELNET_ENABLED": False,
        "SSH_ENABLED": True,
        "PASSWORD_MIN_LENGTH": 12,
        "WEAK_PASSWORD_MIN_LENGTH": 12,
        "SSH_PORT": 22,
        "UNVERIFIED_CONTROL": True,
    }
    norm_config = [
        {"canonical_name": "ADMIN_IDLE_TIMEOUT", "actual_value": "15m0s", "found": True},
        {"canonical_name": "TELNET_ENABLED", "actual_value": "true", "found": True},
        {"canonical_name": "SSH_ENABLED", "actual_value": "active", "found": True},
        {"canonical_name": "PASSWORD_MIN_LENGTH", "actual_value": 14, "found": True},
        {"canonical_name": "WEAK_PASSWORD_MIN_LENGTH", "actual_value": 8, "found": True},
        {"canonical_name": "SSH_PORT", "actual_value": "22", "found": True},
        {"canonical_name": "UNVERIFIED_CONTROL", "actual_value": None, "found": False},
    ]

    res = compliance_service.evaluate_compliance("DEV-TEST", req_config, norm_config)
    findings = {f.canonical_name: f for f in res.findings}

    # ADMIN_IDLE_TIMEOUT 15m0s exceeds required 10 (minutes) -> CONTRADICTION
    assert findings["ADMIN_IDLE_TIMEOUT"].status == "CONTRADICTION"

    # TELNET_ENABLED actual 'true' violates required False -> CONTRADICTION
    assert findings["TELNET_ENABLED"].status == "CONTRADICTION"

    # SSH_ENABLED actual 'active' satisfies required True -> PASSED
    assert findings["SSH_ENABLED"].status in ("PASS", "PASSED")

    # PASSWORD_MIN_LENGTH actual 14 satisfies required min 12 -> PASSED
    assert findings["PASSWORD_MIN_LENGTH"].status in ("PASS", "PASSED")

    # WEAK_PASSWORD_MIN_LENGTH actual 8 violates required min 12 -> CONTRADICTION
    assert findings["WEAK_PASSWORD_MIN_LENGTH"].status == "CONTRADICTION"

    # SSH_PORT actual '22' satisfies required 22 -> PASSED
    assert findings["SSH_PORT"].status in ("PASS", "PASSED")

    # UNVERIFIED_CONTROL missing actual value -> UNVERIFIED
    assert findings["UNVERIFIED_CONTROL"].status == "UNVERIFIED"

    assert res.passed == 3
    assert res.contradictions == 3
    assert res.unverified == 1
