import logging
from typing import Any
from app.services.collectors.base import BaseCollector, RawConfiguration

logger = logging.getLogger(__name__)


class JuniperCollector(BaseCollector):
    """Configuration collector for Juniper Junos network devices."""

    def collect(self, device: Any) -> RawConfiguration:
        device_id = getattr(device, "device_id", str(device))
        hostname = getattr(device, "hostname", "juniper-switch")
        vendor = getattr(device, "vendor", "Juniper")
        model = getattr(device, "model", "EX4300")

        logger.info(f"Initiating configuration collection for Juniper device: {device_id} ({hostname})")

        raw_config_text = f"""## Junos OS configuration dump for device {hostname} ({device_id})
system {{
    host-name {hostname};
    domain-name corp.internal;
    services {{
        ssh {{
            protocol-version v2;
        }}
    }}
}}
snmp {{
    community "public" {{
        authorization read-only;
    }}
    community "private" {{
        authorization read-write;
        clients {{
            0.0.0.0/0;
        }}
    }}
}}
interfaces {{
    ge-0/0/0 {{
        unit 0 {{
            family inet {{
                address 10.240.10.25/24;
            }}
        }}
    }}
}}"""

        logger.info(f"Successfully collected configuration snapshot for Juniper device {device_id}")

        return RawConfiguration(
            device_id=device_id,
            vendor=vendor,
            raw_text=raw_config_text,
            metadata={
                "hostname": hostname,
                "model": model,
                "collection_method": "JUNOS_NETCONF_MOCK",
                "status": "SUCCESS",
            },
        )
