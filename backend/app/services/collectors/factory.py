import logging
from typing import Dict, Type
from app.services.collectors.base import BaseCollector
from app.services.collectors.cisco import CiscoCollector
from app.services.collectors.fortinet import FortinetCollector
from app.services.collectors.juniper import JuniperCollector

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
