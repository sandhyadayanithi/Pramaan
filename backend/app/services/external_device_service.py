"""External (lab-simulated) network device support.

Standard devices are read from PostgreSQL and their configuration is produced by the
vendor collectors in ``app.services.collectors``. External devices are registered by the
user at runtime, discovered on the network, and their configuration is pulled live over
SSH with netmiko. Everything downstream of collection (normalization, matching,
accept/reject, PDF) is shared with the standard workflow.

Nothing in this module touches PostgreSQL: external devices are held in Redis when it is
available and in a process-local store otherwise, so the external workflow runs with no
database at all. The device itself is reached directly over the network - either at one
of the ``EXTERNAL_LAB_*`` lab addresses or at an address the operator supplies (a LAN IP,
or ``127.0.0.1:<port>`` when the simulated device is reached through an SSH tunnel).

A registered external device may also be a Linux or Windows machine rather than a
network device. Those have no running configuration to show, so discovery and
collection hand off to the OS collectors, which read the live system instead; see
``app.services.collectors.linux`` and ``app.services.collectors.windows``.
"""

import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.services.collectors.base import RawConfiguration
from app.services.redis_service import get_redis_client

logger = logging.getLogger(__name__)

EXTERNAL_DEVICE_KEY_PREFIX = "external_device:"
EXTERNAL_DEVICE_TTL_SECONDS = 86400  # 24 hours

# Seconds allowed for a single netmiko TCP/SSH handshake during discovery.
DISCOVERY_TIMEOUT_SECONDS = int(os.getenv("EXTERNAL_LAB_DISCOVERY_TIMEOUT", "8"))
# Seconds allowed for the (much slower) full configuration pull.
COLLECTION_TIMEOUT_SECONDS = int(os.getenv("EXTERNAL_LAB_COLLECTION_TIMEOUT", "20"))


@dataclass(frozen=True)
class LabDeviceProfile:
    """A single simulated network device running in an online lab."""

    lab_key: str
    vendor: str
    model: str
    device_type: str
    netmiko_device_type: str
    host: str
    username: str
    password: str
    command: str
    identity_command: str
    port: int = 22
    conn_timeout: int = DISCOVERY_TIMEOUT_SECONDS
    # "linux" or "windows" when the target is a general-purpose operating system rather
    # than a network device. OS targets are reached with the OS collectors (commands,
    # config files and registry reads) instead of a netmiko `show running-config`.
    os_family: Optional[str] = None


def _lab_env(name: str, suffix: str, default: str) -> str:
    return os.getenv(f"EXTERNAL_LAB_{name}_{suffix}", default)


def _lab_profiles() -> Dict[str, LabDeviceProfile]:
    """The four simulated lab devices Pramaan can connect to.

    Hosts and credentials default to the lab topology values but every field is
    overridable through ``EXTERNAL_LAB_<DEVICE>_<FIELD>`` environment variables so the
    same code runs against a relocated lab without edits.
    """
    return {
        "cisco router": LabDeviceProfile(
            lab_key="cisco router",
            vendor="Cisco IOS-XE",
            model="Cisco Router",
            device_type="Router",
            netmiko_device_type="cisco_ios",
            host=_lab_env("CISCO_ROUTER", "HOST", "192.168.0.200"),
            username=_lab_env("CISCO_ROUTER", "USERNAME", "admin"),
            password=_lab_env("CISCO_ROUTER", "PASSWORD", "PramaanTest123"),
            port=int(_lab_env("CISCO_ROUTER", "PORT", "22")),
            command="show running-config",
            identity_command="show version",
        ),
        "cisco switch": LabDeviceProfile(
            lab_key="cisco switch",
            vendor="Cisco IOS-XE",
            model="Cisco Switch",
            device_type="Switch",
            netmiko_device_type="cisco_ios",
            host=_lab_env("CISCO_SWITCH", "HOST", "192.168.0.201"),
            username=_lab_env("CISCO_SWITCH", "USERNAME", "admin"),
            password=_lab_env("CISCO_SWITCH", "PASSWORD", "PramaanTest123"),
            port=int(_lab_env("CISCO_SWITCH", "PORT", "22")),
            command="show running-config",
            identity_command="show version",
        ),
        "cisco firewall": LabDeviceProfile(
            lab_key="cisco firewall",
            vendor="Cisco ASA",
            model="Cisco ASA Firewall",
            device_type="Firewall",
            netmiko_device_type="cisco_asa",
            host=_lab_env("CISCO_FIREWALL", "HOST", "192.168.0.203"),
            username=_lab_env("CISCO_FIREWALL", "USERNAME", "admin"),
            password=_lab_env("CISCO_FIREWALL", "PASSWORD", "Pramaan@2026X"),
            port=int(_lab_env("CISCO_FIREWALL", "PORT", "22")),
            command="show running-config",
            identity_command="show version",
        ),
        "fortinet firewall": LabDeviceProfile(
            lab_key="fortinet firewall",
            vendor="Fortinet FortiOS",
            model="FortiGate Firewall",
            device_type="Firewall",
            netmiko_device_type="fortinet",
            host=_lab_env("FORTINET_FIREWALL", "HOST", "192.168.0.202"),
            username=_lab_env("FORTINET_FIREWALL", "USERNAME", "admin"),
            password=_lab_env("FORTINET_FIREWALL", "PASSWORD", "PramaanTest123"),
            port=int(_lab_env("FORTINET_FIREWALL", "PORT", "22")),
            command="show full-configuration",
            identity_command="get system status",
        ),
    }


SUPPORTED_LAB_KEYS = ["cisco router", "cisco switch", "cisco firewall", "fortinet firewall"]

# Lab key used when the operator supplies the address of the device directly instead of
# relying on the built-in lab addresses.
DIRECT_LAB_KEY = "direct"

# vendor keyword -> (netmiko device_type, running-config command, identity command)
_DIRECT_VENDOR_MAP = (
    ("asa", ("cisco_asa", "show running-config", "show version")),
    ("nx-os", ("cisco_nxos", "show running-config", "show version")),
    ("nxos", ("cisco_nxos", "show running-config", "show version")),
    ("ios", ("cisco_ios", "show running-config", "show version")),
    ("cisco", ("cisco_ios", "show running-config", "show version")),
    ("forti", ("fortinet", "show full-configuration", "get system status")),
    ("junos", ("juniper_junos", "show configuration", "show version")),
    ("juniper", ("juniper_junos", "show configuration", "show version")),
    ("arista", ("arista_eos", "show running-config", "show version")),
    ("palo", ("paloalto_panos", "show config running", "show system info")),
)

DEFAULT_DIRECT_NETMIKO_TYPE = "cisco_ios"

# vendor keyword -> operating-system family. Checked before the network-vendor table so
# an operator who types "Ubuntu 22.04" gets the Linux collector, not a Cisco driver.
_OS_VENDOR_HINTS = (
    ("windows", "windows"),
    ("microsoft", "windows"),
    ("linux", "linux"),
    ("ubuntu", "linux"),
    ("debian", "linux"),
    ("rhel", "linux"),
    ("red hat", "linux"),
    ("redhat", "linux"),
    ("centos", "linux"),
    ("fedora", "linux"),
    ("rocky", "linux"),
    ("almalinux", "linux"),
    ("suse", "linux"),
    ("amazon linux", "linux"),
    ("unix", "linux"),
)

# Descriptive transport labels for OS targets. Nothing passes these to netmiko: the OS
# collectors own the connection, but the discovery response reports a driver per device.
_OS_TRANSPORT_LABELS = {"linux": "linux_ssh", "windows": "windows_powershell"}
_OS_IDENTITY_COMMANDS = {
    "linux": "uname -a",
    "windows": "[System.Environment]::OSVersion.VersionString",
}
# The OS collectors decide for themselves which commands to run, so there is no single
# "show the configuration" command to record here.
OS_EVIDENCE_COMMAND = "pramaan-os-evidence"


def os_family_for_vendor(vendor: str) -> Optional[str]:
    """``"linux"``/``"windows"`` when this vendor string names an OS, else ``None``."""
    key = _normalize_vendor_key(vendor)
    if not key:
        return None
    for keyword, family in _OS_VENDOR_HINTS:
        if keyword in key:
            return family
    return None


def _direct_vendor_defaults(vendor: str) -> tuple:
    """Best-guess transport label and commands for a free-text vendor string."""
    os_family = os_family_for_vendor(vendor)
    if os_family:
        return (
            _OS_TRANSPORT_LABELS[os_family],
            OS_EVIDENCE_COMMAND,
            _OS_IDENTITY_COMMANDS[os_family],
        )

    key = _normalize_vendor_key(vendor)
    for keyword, defaults in _DIRECT_VENDOR_MAP:
        if keyword in key:
            return defaults
    return (DEFAULT_DIRECT_NETMIKO_TYPE, "show running-config", "show version")


def direct_lab_profile(vendor: str, connection: Dict[str, Any]) -> LabDeviceProfile:
    """Build a profile for a device whose address the operator entered by hand.

    Only ``host`` is required; the netmiko device type and the config command are derived
    from the vendor string unless the caller overrides them. This is the path used when
    the simulated device runs on another machine on the network, or is port-forwarded to
    localhost through an SSH tunnel.
    """
    host = str(connection.get("host") or "").strip()
    if not host:
        raise ValueError("A host or IP address is required to connect to an external device.")

    netmiko_type, command, identity_command = _direct_vendor_defaults(vendor)
    netmiko_type = (connection.get("netmiko_device_type") or netmiko_type).strip()
    command = (connection.get("command") or command).strip()

    os_family = os_family_for_vendor(vendor)
    default_device_type = "Server" if os_family else "Network device"

    return LabDeviceProfile(
        lab_key=DIRECT_LAB_KEY,
        vendor=vendor.strip() or netmiko_type,
        model=(connection.get("model") or f"{vendor.strip()} device").strip(),
        device_type=(connection.get("device_type") or default_device_type).strip(),
        netmiko_device_type=netmiko_type,
        host=host,
        username=str(connection.get("username") or "admin"),
        password=str(connection.get("password") or ""),
        port=int(connection.get("port") or 22),
        command=command,
        identity_command=identity_command,
        os_family=os_family,
    )


def _sort_index(lab_key: str) -> int:
    """Ordering position for a lab key; hand-entered targets sort first."""
    if lab_key == DIRECT_LAB_KEY:
        return -1
    try:
        return SUPPORTED_LAB_KEYS.index(lab_key)
    except ValueError:
        return len(SUPPORTED_LAB_KEYS)

# Words that narrow a vendor string down to one class of lab device.
_ROLE_HINTS = {
    "router": ("router", "routing", "rtr", "edge", "gateway"),
    "switch": ("switch", "switching", "sw", "l2", "l3"),
    "firewall": ("firewall", "fw", "asa", "fortigate", "forti", "ngfw", "utm"),
}


def _normalize_vendor_key(vendor: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", re.sub(r"\s+", " ", vendor.strip().lower())).strip()


def _role_of(lab_key: str) -> str:
    return lab_key.rsplit(" ", 1)[-1]


def candidate_lab_profiles(vendor: str) -> List[LabDeviceProfile]:
    """Resolve a free-text vendor string to the lab devices it could refer to.

    ``"Cisco ASA"`` narrows to one profile; a bare ``"Cisco"`` matches all three Cisco
    labs and the ambiguity is resolved by discovery - whichever of them is reachable is
    the device that is actually nearby.
    """
    profiles = _lab_profiles()
    key = _normalize_vendor_key(vendor)
    if not key:
        raise ValueError("Vendor must be provided to locate a lab device.")

    tokens = set(key.split())

    # Exact lab key, e.g. "cisco switch".
    if key in profiles:
        return [profiles[key]]

    manufacturers = {"cisco": ("cisco",), "fortinet": ("fortinet", "fortigate", "forti")}
    matched_manufacturers = {
        name for name, aliases in manufacturers.items()
        if any(alias in key for alias in aliases)
    }

    if not matched_manufacturers:
        if os_family_for_vendor(vendor):
            raise ValueError(
                f"'{vendor}' is an operating system, which has no built-in lab address. "
                f"Enter the host, port and credentials of the machine to audit it."
            )
        raise ValueError(
            f"Unsupported external lab vendor '{vendor}'. "
            f"Supported lab devices: {', '.join(SUPPORTED_LAB_KEYS)}."
        )

    candidates = [
        profile for lab_key, profile in profiles.items()
        if lab_key.split(" ", 1)[0] in matched_manufacturers
    ]

    # If the vendor string also names a role ("cisco asa", "edge router"), narrow further.
    named_roles = {
        role for role, hints in _ROLE_HINTS.items()
        if any(hint in tokens or hint in key for hint in hints)
    }
    if named_roles:
        narrowed = [p for p in candidates if _role_of(p.lab_key) in named_roles]
        if narrowed:
            candidates = narrowed

    if not candidates:
        raise ValueError(
            f"Unsupported external lab vendor '{vendor}'. "
            f"Supported lab devices: {', '.join(SUPPORTED_LAB_KEYS)}."
        )

    return sorted(candidates, key=lambda p: SUPPORTED_LAB_KEYS.index(p.lab_key))


def resolve_lab_profile(vendor: str) -> LabDeviceProfile:
    """First candidate for a vendor string. Prefer ``candidate_lab_profiles`` + discovery."""
    return candidate_lab_profiles(vendor)[0]


def _connection_config(profile: LabDeviceProfile) -> Dict[str, Any]:
    return {
        "device_type": profile.netmiko_device_type,
        "host": profile.host,
        "port": profile.port,
        "username": profile.username,
        "password": profile.password,
        "command": profile.command,
        "conn_timeout": profile.conn_timeout,
        "os_family": profile.os_family,
    }


def _external_device_key(device_id: str) -> str:
    return f"{EXTERNAL_DEVICE_KEY_PREFIX}{device_id}"


# Used whenever Redis is not reachable. External device support must never depend on an
# external datastore being up: the operator has entered the details in this process.
_memory_store: Dict[str, str] = {}


def _save(payload: Dict[str, Any]) -> Dict[str, Any]:
    key = _external_device_key(payload["device_id"])
    serialized = json.dumps(payload)

    client = get_redis_client()
    if client is not None:
        try:
            client.setex(key, EXTERNAL_DEVICE_TTL_SECONDS, serialized)
            return payload
        except Exception as err:
            logger.warning("Redis write failed (%s); keeping external device in memory.", err)
    else:
        logger.warning(
            "Redis is unavailable, so external device '%s' is stored in this process only.",
            payload["device_id"],
        )

    _memory_store[key] = serialized
    return payload


def register_external_device(
    device_id: str,
    device_name: str,
    vendor: str,
    connection: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Persist an operator-entered external device before discovery runs.

    When ``connection`` carries a host, that single address is the only candidate: the
    device is contacted exactly where the operator said it is, and the vendor string only
    decides which netmiko driver and config command to use. Without a host, the built-in
    lab addresses for the vendor are the candidates and discovery finds the live one.
    """
    if connection and str(connection.get("host") or "").strip():
        candidates = [direct_lab_profile(vendor, connection)]
    else:
        candidates = candidate_lab_profiles(vendor)
    primary = candidates[0]

    payload = {
        "device_id": device_id,
        "hostname": device_name,
        "vendor": primary.vendor,
        "model": primary.model,
        "device_type": primary.device_type,
        "required_configuration": {},
        "is_external": True,
        "declared_vendor": vendor,
        "lab_key": primary.lab_key,
        "candidate_lab_keys": [p.lab_key for p in candidates],
        # Hand-entered targets are not in the built-in table, so the profile travels with
        # the device record and rescan/bind keep working across requests.
        "custom_profiles": {
            p.lab_key: _profile_as_dict(p) for p in candidates if p.lab_key == DIRECT_LAB_KEY
        },
        "bound": False,
        "connection_config": _connection_config(primary),
    }

    _save(payload)
    logger.info(
        "Registered external device '%s' targeting %s at %s:%s",
        device_id,
        ", ".join(payload["candidate_lab_keys"]),
        primary.host,
        primary.port,
    )
    return payload


def _profile_as_dict(profile: LabDeviceProfile) -> Dict[str, Any]:
    return {
        "lab_key": profile.lab_key,
        "vendor": profile.vendor,
        "model": profile.model,
        "device_type": profile.device_type,
        "netmiko_device_type": profile.netmiko_device_type,
        "host": profile.host,
        "username": profile.username,
        "password": profile.password,
        "command": profile.command,
        "identity_command": profile.identity_command,
        "port": profile.port,
        "os_family": profile.os_family,
    }


def _profiles_for(device: Dict[str, Any]) -> Dict[str, LabDeviceProfile]:
    """Every profile this device may be pointed at: built-in labs plus its own target."""
    profiles = _lab_profiles()
    for lab_key, data in (device.get("custom_profiles") or {}).items():
        profiles[lab_key] = LabDeviceProfile(**data)
    return profiles


def get_external_device(device_id: str) -> Optional[Dict[str, Any]]:
    key = _external_device_key(device_id)
    raw = None

    client = get_redis_client()
    if client is not None:
        try:
            raw = client.get(key)
        except Exception as err:
            logger.warning("Could not read external device '%s' from Redis: %s", device_id, err)

    if not raw:
        raw = _memory_store.get(key)

    if not raw:
        return None
    return json.loads(raw)


def _connect_handler():
    try:
        from netmiko import ConnectHandler
    except ImportError as err:  # pragma: no cover - dependency guard
        raise RuntimeError(
            "netmiko is required for external device support. Install it with: pip install netmiko"
        ) from err
    return ConnectHandler


def _netmiko_params(connection: Dict[str, Any], conn_timeout: int) -> Dict[str, Any]:
    return {
        "device_type": connection["device_type"],
        "host": connection["host"],
        "port": connection.get("port", 22),
        "username": connection["username"],
        "password": connection["password"],
        "conn_timeout": conn_timeout,
    }


def _probe_os_host(profile: LabDeviceProfile, result: Dict[str, Any]) -> Dict[str, Any]:
    """Reachability check for a Linux/Windows target, using the OS transports.

    netmiko drives network CLIs; an operating system is reached with a plain shell or
    PowerShell, so discovery asks the same runner the collector will later use.
    """
    from app.services.collectors.os_runner import build_runner

    try:
        runner = build_runner({"connection_config": _connection_config(profile)}, profile.os_family)
    except Exception as err:
        result["error"] = f"{type(err).__name__}: {err}"
        logger.info("%s host at %s is not reachable: %s", profile.os_family, profile.host, err)
        return result

    try:
        identity = runner.identify()
        if identity.error or not identity.combined.strip():
            result["error"] = identity.error or f"'{runner.identity_command}' returned nothing"
            return result

        result["reachable"] = True
        result["identity"] = "\n".join(identity.combined.splitlines()[:6])

        hostname = runner.run(
            "hostname" if profile.os_family == "linux" else "$env:COMPUTERNAME"
        )
        if hostname.ok and hostname.text:
            result["detected_hostname"] = hostname.text.splitlines()[0].strip()
    finally:
        runner.close()

    logger.info(
        "Discovered nearby %s host '%s' at %s",
        profile.os_family,
        result.get("detected_hostname") or "unknown hostname",
        profile.host,
    )
    return result


def _probe(profile: LabDeviceProfile) -> Dict[str, Any]:
    """Attempt an SSH handshake with one lab device and read back its identity."""
    result: Dict[str, Any] = {
        "lab_key": profile.lab_key,
        "vendor": profile.vendor,
        "model": profile.model,
        "device_type": profile.device_type,
        "host": profile.host,
        "port": profile.port,
        "netmiko_device_type": profile.netmiko_device_type,
        "reachable": False,
        "detected_hostname": None,
        "identity": None,
        "error": None,
    }

    if profile.os_family:
        return _probe_os_host(profile, result)

    try:
        ConnectHandler = _connect_handler()
        conn = ConnectHandler(**_netmiko_params(_connection_config(profile), DISCOVERY_TIMEOUT_SECONDS))
    except Exception as err:
        result["error"] = f"{type(err).__name__}: {err}"
        logger.info("Lab device '%s' at %s is not reachable: %s", profile.lab_key, profile.host, err)
        return result

    try:
        result["reachable"] = True
        try:
            result["detected_hostname"] = conn.find_prompt().strip().rstrip("#>$")
        except Exception as err:
            logger.debug("Could not read prompt from %s: %s", profile.host, err)
        try:
            identity = conn.send_command(profile.identity_command)
            result["identity"] = "\n".join(identity.splitlines()[:6]) if identity else None
        except Exception as err:
            logger.debug("Identity command failed on %s: %s", profile.host, err)
    finally:
        try:
            conn.disconnect()
        except Exception:
            pass

    logger.info(
        "Discovered nearby lab device '%s' (%s) at %s",
        profile.lab_key,
        result.get("detected_hostname") or "unknown hostname",
        profile.host,
    )
    return result


def discover_nearby_devices(device: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Probe every lab device the registered vendor could refer to, in parallel.

    Returns one entry per candidate - reachable ones first - so the UI can show both
    what was found and what was tried but did not answer.
    """
    lab_keys = device.get("candidate_lab_keys") or [device["lab_key"]]
    profiles = _profiles_for(device)
    candidates = [profiles[key] for key in lab_keys if key in profiles]

    if not candidates:
        return []

    with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
        results = list(pool.map(_probe, candidates))

    results.sort(key=lambda r: (not r["reachable"], _sort_index(r["lab_key"])))
    return results


def bind_lab_device(device_id: str, lab_key: str) -> Dict[str, Any]:
    """Lock a registered external device onto one discovered lab device."""
    device = get_external_device(device_id)
    if not device:
        raise LookupError(f"External device '{device_id}' is not registered (or its session expired).")

    profiles = _profiles_for(device)
    if lab_key not in profiles:
        raise ValueError(
            f"Unknown lab device '{lab_key}'. Supported lab devices: {', '.join(SUPPORTED_LAB_KEYS)}."
        )
    if lab_key not in (device.get("candidate_lab_keys") or [device["lab_key"]]):
        raise ValueError(
            f"Lab device '{lab_key}' does not match vendor '{device.get('declared_vendor')}' "
            f"declared for '{device_id}'."
        )

    profile = profiles[lab_key]
    device.update(
        {
            "lab_key": profile.lab_key,
            "vendor": profile.vendor,
            "model": profile.model,
            "device_type": profile.device_type,
            "bound": True,
            "connection_config": _connection_config(profile),
        }
    )
    _save(device)
    logger.info("Bound external device '%s' to lab device '%s'", device_id, lab_key)
    return device


def collect_os_evidence_from_host(device: Dict[str, Any], os_family: str) -> RawConfiguration:
    """Collect real security evidence off a registered Linux/Windows host.

    The OS collector reads the machine itself - service states, configuration files,
    kernel parameters, the registry - so there is no running configuration to fetch and
    nothing about the vendor-device path is involved.
    """
    from app.services.collectors.factory import get_os_collector

    logger.info(
        "Collecting %s security evidence from external host '%s' at %s",
        os_family,
        device["device_id"],
        device["connection_config"].get("host"),
    )
    return get_os_collector(os_family).collect(device)


def collect_external_configuration(device: Dict[str, Any]) -> RawConfiguration:
    """Pull the live running configuration off the bound lab device over SSH."""
    connection = device["connection_config"]
    device_id = device["device_id"]

    # A Linux or Windows target has no running configuration to show; its evidence is
    # read off the live system by the OS collector instead.
    os_family = connection.get("os_family") or os_family_for_vendor(
        device.get("declared_vendor") or device.get("vendor") or ""
    )
    if os_family:
        return collect_os_evidence_from_host(device, os_family)

    logger.info(
        "Collecting configuration from external lab device '%s' at %s:%s (%s)",
        device_id,
        connection["host"],
        connection.get("port", 22),
        connection["device_type"],
    )

    ConnectHandler = _connect_handler()
    conn = ConnectHandler(**_netmiko_params(connection, COLLECTION_TIMEOUT_SECONDS))
    try:
        detected_hostname = None
        try:
            detected_hostname = conn.find_prompt().strip().rstrip("#>$")
        except Exception:
            pass
        config_text = conn.send_command(connection["command"], read_timeout=COLLECTION_TIMEOUT_SECONDS * 6)
    finally:
        try:
            conn.disconnect()
        except Exception:
            pass

    if not config_text or not config_text.strip():
        raise RuntimeError(
            f"Empty configuration returned by '{connection['command']}' "
            f"on lab device at {connection['host']}."
        )

    return RawConfiguration(
        device_id=device_id,
        vendor=device["vendor"],
        raw_text=config_text,
        metadata={
            "hostname": detected_hostname or device.get("hostname", device_id),
            "model": device.get("model", ""),
            "collection_method": "NETMIKO_SSH",
            "lab_key": device.get("lab_key"),
            "lab_host": connection["host"],
            "lab_device_type": connection["device_type"],
            "command": connection["command"],
            "status": "SUCCESS",
        },
    )


class ExternalDeviceRecord:
    """Duck-typed stand-in for the ``Device`` ORM model.

    The audit routes only read attributes off the device, so an external device can flow
    through the exact same normalize / compliance / report code path as a stored one.
    """

    def __init__(self, data: Dict[str, Any]):
        self.device_id = data["device_id"]
        self.hostname = data.get("hostname", data["device_id"])
        self.vendor = data.get("vendor", "")
        self.model = data.get("model", "")
        self.device_type = data.get("device_type", "")
        self.required_configuration = data.get("required_configuration") or {}
        self.is_external = True
        self.lab_key = data.get("lab_key")


def external_device_as_model(device: Dict[str, Any]) -> ExternalDeviceRecord:
    """Return a ``Device``-like object for routes that expect ORM attributes."""
    return ExternalDeviceRecord(device)
