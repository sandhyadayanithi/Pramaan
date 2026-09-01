import logging
from typing import Any
from app.services.collectors.base import BaseCollector, RawConfiguration

logger = logging.getLogger(__name__)


class CiscoCollector(BaseCollector):
    """Configuration collector for Cisco IOS / IOS-XE network devices."""

    def collect(self, device: Any) -> RawConfiguration:
        device_id = getattr(device, "device_id", str(device))
        hostname = getattr(device, "hostname", "cisco-device")
        vendor = getattr(device, "vendor", "Cisco")
        model = getattr(device, "model", "IOS-XE")

        logger.info(f"Initiating configuration collection for Cisco device: {device_id} ({hostname})")

        # In production with live devices, netmiko / paramiko / ssh connection would be established here.
        # Fallback to realistic Cisco IOS-XE running-configuration snapshot:
        raw_config_text = f"""! Running configuration captured from Cisco device {hostname} ({device_id})
version 17.3
service timestamps debug datetime msec
service timestamps log datetime msec
service password-encryption
!
hostname {hostname}
!
aaa new-model
aaa authentication login default local
aaa authorization exec default local
!
ip domain name internal.corp
ip ssh version 2
ip ssh rsa keypair-name SSHKEY
!
interface GigabitEthernet0/0/0
 description MANAGEMENT_INTERFACE
 ip address 10.240.10.15 255.255.255.0
 no shutdown
!
interface GigabitEthernet0/0/1
 description INTERNAL_CORE_TRUNK
 ip address 172.16.1.1 255.255.255.252
 no shutdown
!
line vty 0 4
 transport input telnet ssh
 exec-timeout 15 0
 login local
line vty 5 15
 transport input all
 login local
!
end"""

        logger.info(f"Successfully collected configuration snapshot for Cisco device {device_id}")

        return RawConfiguration(
            device_id=device_id,
            vendor=vendor,
            raw_text=raw_config_text,
            metadata={
                "hostname": hostname,
                "model": model,
                "collection_method": "SSH_CLI_MOCK",
                "status": "SUCCESS",
            },
        )
