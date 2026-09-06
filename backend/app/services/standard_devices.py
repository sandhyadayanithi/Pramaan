"""The built-in standard (non-external) device catalog.

Standard devices normally come from PostgreSQL. This catalog is the fallback used when
the database is unavailable so the standard workflow - and the device dropdown on the
landing page - keeps working locally without a seeded database.
"""

from typing import Any, Dict, List

# device_id -> (vendor, model, device_type)
STANDARD_DEVICE_CATALOG: Dict[str, tuple] = {
    "R-CORE-01": ("Cisco IOS-XE", "Cisco Router", "Router"),
    "FW-PROD-02": ("Fortinet FortiOS", "FortiGate Firewall", "Firewall"),
    "SW-DIST-04": ("Juniper Junos", "Juniper Switch", "Switch"),
}


def standard_device_list() -> List[Dict[str, Any]]:
    """The catalog shaped like ``DeviceListOut`` rows."""
    return [
        {
            "device_id": device_id,
            "hostname": device_id,
            "vendor": vendor,
            "model": model,
            "device_type": device_type,
            "is_connected": False,
        }
        for device_id, (vendor, model, device_type) in STANDARD_DEVICE_CATALOG.items()
    ]
