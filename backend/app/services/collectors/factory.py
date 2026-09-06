import logging
from typing import Dict, Type
from app.services.collectors.base import BaseCollector
from app.services.collectors.cisco import CiscoCollector
from app.services.collectors.fortinet import FortinetCollector
from app.services.collectors.juniper import JuniperCollector
from app.services.collectors.linux import LinuxCollector
from app.services.collectors.windows import WindowsCollector

logger = logging.getLogger(__name__)

VENDOR_COLLECTOR_MAP: Dict[str, Type[BaseCollector]] = {
    "cisco": CiscoCollector,
    "cisco ios": CiscoCollector,
    "cisco ios-xe": CiscoCollector,
    "fortinet": FortinetCollector,
    "fortigate": FortinetCollector,
    "fortios": FortinetCollector,
    "juniper": JuniperCollector,
    "junos": JuniperCollector,
    # Operating systems. Unlike a network device these have no running-config to show:
    # the collector interrogates the live system instead (see linux.py / windows.py).
    "linux": LinuxCollector,
    "ubuntu": LinuxCollector,
    "debian": LinuxCollector,
    "rhel": LinuxCollector,
    "red hat": LinuxCollector,
    "centos": LinuxCollector,
    "fedora": LinuxCollector,
    "rocky": LinuxCollector,
    "almalinux": LinuxCollector,
    "suse": LinuxCollector,
    "amazon linux": LinuxCollector,
    "windows": WindowsCollector,
    "windows server": WindowsCollector,
    "microsoft windows": WindowsCollector,
}


def get_collector(vendor: str) -> BaseCollector:
    """Factory function to resolve and instantiate the appropriate vendor collector.

    Raises:
        ValueError: If the vendor is unsupported.
    """
    if not vendor:
        raise ValueError("Device vendor must be specified.")

    normalized_vendor = vendor.strip().lower()

    # Direct match or partial match lookup
    for key, collector_cls in VENDOR_COLLECTOR_MAP.items():
        if key in normalized_vendor or normalized_vendor in key:
            logger.info(f"Resolved vendor '{vendor}' to collector '{collector_cls.__name__}'")
            return collector_cls()

    supported_vendors = list(set(VENDOR_COLLECTOR_MAP.keys()))
    error_msg = f"Unsupported device vendor: '{vendor}'. Supported vendors include: {', '.join(sorted(supported_vendors))}"
    logger.error(error_msg)
    raise ValueError(error_msg)


# Operating-system family -> collector, for callers that already know the family (the
# external-device flow resolves it from the operator's vendor string during discovery).
OS_FAMILY_COLLECTOR_MAP: Dict[str, Type[BaseCollector]] = {
    "linux": LinuxCollector,
    "windows": WindowsCollector,
}


def get_os_collector(os_family: str) -> BaseCollector:
    """Instantiate the collector for an operating-system family.

    Raises:
        ValueError: If the family is not one Pramaan collects.
    """
    collector_cls = OS_FAMILY_COLLECTOR_MAP.get((os_family or "").strip().lower())
    if collector_cls is None:
        raise ValueError(
            f"Unsupported operating system family: '{os_family}'. "
            f"Supported families: {', '.join(sorted(OS_FAMILY_COLLECTOR_MAP))}."
        )
    logger.info("Resolved OS family '%s' to collector '%s'", os_family, collector_cls.__name__)
    return collector_cls()
