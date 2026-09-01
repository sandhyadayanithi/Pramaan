import logging
from typing import Any
from app.services.collectors.base import BaseCollector, RawConfiguration

logger = logging.getLogger(__name__)


class FortinetCollector(BaseCollector):
    """Configuration collector for Fortinet FortiOS firewall devices."""

    def collect(self, device: Any) -> RawConfiguration:
        device_id = getattr(device, "device_id", str(device))
        hostname = getattr(device, "hostname", "fortigate-fw")
        vendor = getattr(device, "vendor", "Fortinet")
        model = getattr(device, "model", "FortiGate-100F")

        logger.info(f"Initiating configuration collection for Fortinet device: {device_id} ({hostname})")

        raw_config_text = f"""# FortiOS configuration dump for device {hostname} ({device_id})
# config-version=FG100F-7.4.2-FW-build2578-240115
config global
    config system global
        set hostname "{hostname}"
        set timezone 04
        set admin-sport 8443
    end
    config system interface
        edit "port1"
            set vdom "root"
            set ip 198.51.100.2 255.255.255.0
            set allowaccess ping https ssh
            set type physical
            set role wan
        next
        edit "mgmt0"
            set vdom "root"
            set ip 10.240.10.1 255.255.255.0
            set allowaccess ping https ssh snmp
            set type physical
            set role lan
        next
    end
end"""

        logger.info(f"Successfully collected configuration snapshot for Fortinet device {device_id}")

        return RawConfiguration(
            device_id=device_id,
            vendor=vendor,
            raw_text=raw_config_text,
            metadata={
                "hostname": hostname,
                "model": model,
                "collection_method": "FORTIOS_REST_MOCK",
                "status": "SUCCESS",
            },
        )
