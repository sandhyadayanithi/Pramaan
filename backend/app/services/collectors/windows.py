"""Windows security-posture collector.

Reads the *actual* state of a Windows host through PowerShell and the interfaces Windows
itself exposes: service states, ``net accounts`` and the local security policy exported
by ``secedit``, ``Get-NetFirewallProfile`` / ``Get-NetFirewallRule``, ``auditpol``,
``w32tm``, ``Get-NetAdapter``, the OpenSSH server's ``sshd_config`` and the policy keys
under ``HKLM``.

As on Linux, a control is only answered from what the host returned. Commands that need
rights this session does not have (``secedit``, ``auditpol``) report unknown with the
reason rather than a guess.
"""

import logging
import re
from typing import Any, Dict, Optional, Set, Tuple

from app.services.collectors.base import BaseCollector, RawConfiguration
from app.services.collectors.os_evidence import ControlEvidence, unknown
from app.services.collectors.os_runner import CommandResult, CommandRunner

logger = logging.getLogger(__name__)

OS_FAMILY = "windows"

SSHD_CONFIG_PATH = r"$env:ProgramData\ssh\sshd_config"
POLICY_SYSTEM_KEY = r"HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
TERMINAL_SERVICES_KEY = r"HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services"
TCPIP_PARAMETERS_KEY = r"HKLM:\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
WINDOWS_UPDATE_AU_KEY = r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
EVENT_FORWARDING_KEY = (
    r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\EventLog\EventForwarding\SubscriptionManager"
)

HTTP_MANAGEMENT_PORTS = (80, 8080, 5985)
HTTPS_MANAGEMENT_PORTS = (443, 8443, 5986)

# PowerShell prints nothing for an absent value, so probes distinguish "no output" from
# "False" by asking for an explicit marker.
ABSENT = "__ABSENT__"


class _WindowsSystem:
    """Cached, failure-tolerant access to one Windows host."""

    def __init__(self, runner: CommandRunner):
        self.runner = runner
        self._results: Dict[str, CommandResult] = {}

    def run(self, command: str) -> CommandResult:
        if command not in self._results:
            self._results[command] = self.runner.run(command)
        return self._results[command]

    # ---------------------------------------------------------------- primitives

    def service_status(self, name: str) -> Tuple[Optional[str], str, str]:
        """A service's status, ``None`` when the query itself failed.

        A service that does not exist returns the ABSENT marker, which is a real answer:
        the feature is not installed.
        """
        command = (
            f"$s = Get-Service -Name '{name}' -ErrorAction SilentlyContinue; "
            f"if ($s) {{ $s.Status.ToString() }} else {{ '{ABSENT}' }}"
        )
        result = self.run(command)
        if not result.ok or not result.text:
            return None, command, result.combined
        return result.text, command, result.text

    def service_running(self, *names: str) -> Tuple[Optional[bool], Optional[str], str]:
        """Whether any of ``names`` is running."""
        answers = []
        sources = []
        raws = []
        for name in names:
            status, source, raw = self.service_status(name)
            sources.append(source)
            raws.append(f"{name}: {raw}")
            if status is None:
                continue
            answers.append(status.lower() == "running")
        if not answers:
            return None, sources[0] if sources else None, "\n".join(raws)
        return any(answers), "; ".join(sources), "\n".join(raws)

    def registry_value(self, key: str, name: str) -> Tuple[Optional[str], str, str]:
        """A registry value, the ABSENT marker when unset, ``None`` when unreadable."""
        command = (
            f"$v = Get-ItemProperty -Path '{key}' -Name '{name}' -ErrorAction SilentlyContinue; "
            f"if ($null -ne $v) {{ $v.'{name}' }} else {{ '{ABSENT}' }}"
        )
        result = self.run(command)
        if not result.ok or not result.text:
            return None, f"registry {key}\\{name}", result.combined
        return result.text, f"registry {key}\\{name}", result.text

    def registry_int(self, key: str, name: str) -> Tuple[Optional[int], str, str]:
        value, source, raw = self.registry_value(key, name)
        if value is None or value == ABSENT:
            return None, source, raw
        match = re.search(r"-?\d+", value)
        return (int(match.group(0)) if match else None), source, raw

    def listening_ports(self) -> Tuple[Optional[Set[int]], str, str]:
        command = (
            "(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
            "Select-Object -ExpandProperty LocalPort) -join ','"
        )
        result = self.run(command)
        if not result.ok or not result.text:
            return None, command, result.combined
        return {int(port) for port in re.findall(r"\d+", result.text)}, command, result.text

    def port_open(self, *ports: int) -> Tuple[Optional[bool], str, str]:
        listening, source, raw = self.listening_ports()
        if listening is None:
            return None, source, raw
        matched = sorted(set(ports) & listening)
        return bool(matched), source, f"listening ports matched: {matched or 'none'}"

    def sshd_settings(self) -> Tuple[Dict[str, str], str, str]:
        """The OpenSSH server configuration, if the server is installed."""
        command = f"if (Test-Path '{SSHD_CONFIG_PATH}') {{ Get-Content '{SSHD_CONFIG_PATH}' }} else {{ '{ABSENT}' }}"
        result = self.run(command)
        source = r"%ProgramData%\ssh\sshd_config"
        if not result.ok or not result.text or ABSENT in result.text:
            return {}, source, result.combined

        settings: Dict[str, str] = {}
        for line in result.text.splitlines():
            line = line.split("#", 1)[0].strip()
            parts = line.split(None, 1)
            if len(parts) == 2:
                settings.setdefault(parts[0].lower(), parts[1].strip())
        return settings, source, result.text

    def net_accounts(self) -> Tuple[Optional[str], str]:
        result = self.run("net accounts")
        if not result.ok or not result.text:
            return None, result.combined
        return result.text, result.text

    def security_policy(self) -> Tuple[Dict[str, int], str, str]:
        """Numeric local security policy settings exported by ``secedit``.

        ``secedit`` needs administrative rights; when it is refused the probes that rely
        on it report unknown.
        """
        command = (
            "$f = Join-Path $env:TEMP 'pramaan-secpol.inf'; "
            "secedit /export /areas SECURITYPOLICY /cfg $f /quiet | Out-Null; "
            "if (Test-Path $f) { Get-Content $f; Remove-Item $f -Force } "
            f"else {{ '{ABSENT}' }}"
        )
        result = self.run(command)
        if not result.ok or not result.text or ABSENT in result.text:
            return {}, "secedit /export", result.combined

        settings = {
            key.lower(): int(value)
            for key, value in re.findall(r"^\s*([A-Za-z]+)\s*=\s*(-?\d+)\s*$", result.text, re.MULTILINE)
        }
        return settings, "secedit /export", result.text

    def firewall_profiles(self) -> Tuple[Dict[str, Dict[str, str]], str, str]:
        command = (
            "Get-NetFirewallProfile -ErrorAction SilentlyContinue | "
            "ForEach-Object { \"$($_.Name)|$($_.Enabled)|$($_.DefaultInboundAction)\" }"
        )
        result = self.run(command)
        if not result.ok or not result.text:
            return {}, command, result.combined

        profiles: Dict[str, Dict[str, str]] = {}
        for line in result.text.splitlines():
            parts = [part.strip() for part in line.split("|")]
            if len(parts) == 3 and parts[0]:
                profiles[parts[0]] = {"enabled": parts[1], "inbound": parts[2]}
        return profiles, command, result.text

    def firewall_rule_count(self) -> Tuple[Optional[int], str, str]:
        command = "@(Get-NetFirewallRule -Enabled True -ErrorAction SilentlyContinue).Count"
        result = self.run(command)
        if not result.ok or not result.text:
            return None, command, result.combined
        match = re.search(r"\d+", result.text)
        return (int(match.group(0)) if match else None), command, result.text

    def auditpol(self, subcategory: str) -> Tuple[Optional[str], str, str]:
        command = f'auditpol /get /subcategory:"{subcategory}"'
        result = self.run(command)
        if not result.ok or not result.text:
            return None, command, result.combined
        return result.text, command, result.text


def _boolean(
    name: str,
    value: Optional[bool],
    source: Optional[str],
    raw: str,
    meaning: str,
    category: str,
    reason: str = "the host did not return a readable answer",
    note: Optional[str] = None,
) -> ControlEvidence:
    if value is None:
        return unknown(name, reason, source, security_meaning=meaning, category=category)
    return ControlEvidence(
        canonical_name=name,
        value=bool(value),
        source_field=source,
        security_meaning=meaning,
        category=category,
        raw_output=raw,
        note=note,
    )


class WindowsProbes:
    """One method per canonical control, each answering only from observed state."""

    def __init__(self, system: _WindowsSystem):
        self.system = system

    # ------------------------------------------------------------ remote management

    def ssh_enabled(self) -> ControlEvidence:
        running, source, raw = self.system.service_running("sshd")
        if running is None:
            running, source, raw = self.system.port_open(22)
        return _boolean("SSH_ENABLED", running, source, raw,
                        "OpenSSH server available for encrypted administration", "remote_management",
                        "neither the service list nor the listening ports could be read")

    def ssh_version(self) -> ControlEvidence:
        settings, source, raw = self.system.sshd_settings()
        if "protocol" in settings:
            match = re.search(r"\d+", settings["protocol"])
            if match:
                return ControlEvidence("SSH_VERSION", int(match.group(0)), source,
                                       "SSH protocol version accepted by the server",
                                       "remote_management", raw)

        banner = self.system.run("(ssh -V) 2>&1")
        match = re.search(r"OpenSSH_for_Windows_(\d+)\.(\d+)|OpenSSH_(\d+)\.(\d+)", banner.combined)
        if match:
            numbers = [int(group) for group in match.groups() if group]
            major, minor = numbers[0], numbers[1]
            if (major, minor) >= (7, 4):
                return ControlEvidence(
                    "SSH_VERSION", 2, "ssh -V",
                    "SSH protocol version accepted by the server", "remote_management",
                    banner.combined,
                    note=f"OpenSSH for Windows {major}.{minor} implements SSHv2 only",
                )

        return unknown("SSH_VERSION",
                       "no OpenSSH server configuration or version banner was readable",
                       source, security_meaning="SSH protocol version", category="remote_management")

    def telnet_enabled(self) -> ControlEvidence:
        running, source, raw = self.system.service_running("TlntSvr")
        if running:
            return _boolean("TELNET_ENABLED", True, source, raw,
                            "Cleartext Telnet service", "remote_management")

        listening, port_source, port_raw = self.system.port_open(23)
        if listening is None:
            return _boolean("TELNET_ENABLED", running, source, raw,
                            "Cleartext Telnet service", "remote_management",
                            "neither the service list nor the listening ports could be read")
        return _boolean("TELNET_ENABLED", bool(running) or listening, port_source, port_raw,
                        "Cleartext Telnet service", "remote_management")

    def http_management_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.port_open(*HTTP_MANAGEMENT_PORTS)
        return _boolean("HTTP_MANAGEMENT_ENABLED", value, source, raw,
                        "Unencrypted HTTP management endpoint listening (WinRM/web console)",
                        "remote_management", "the listening ports could not be read")

    def https_management_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.port_open(*HTTPS_MANAGEMENT_PORTS)
        return _boolean("HTTPS_MANAGEMENT_ENABLED", value, source, raw,
                        "TLS-protected management endpoint listening (WinRM/web console)",
                        "remote_management", "the listening ports could not be read")

    def admin_https_redirect(self) -> ControlEvidence:
        return unknown(
            "ADMIN_HTTPS_REDIRECT",
            "Windows exposes WinRM listeners per transport rather than redirecting HTTP to HTTPS",
            security_meaning="Administrative web console forces HTTPS", category="remote_management",
        )

    # ------------------------------------------------------------ authentication

    def aaa_enabled(self) -> ControlEvidence:
        command = "(Get-CimInstance Win32_ComputerSystem).PartOfDomain"
        result = self.system.run(command)
        if not result.ok or not result.text:
            return unknown("AAA_ENABLED", "the computer's domain membership could not be read",
                           command, security_meaning="Centralised AAA (domain authentication)",
                           category="authentication")
        joined = result.text.strip().lower() == "true"
        return ControlEvidence(
            "AAA_ENABLED", joined, command,
            "Centralised AAA (domain authentication)", "authentication", result.text,
            note=None if joined else "the host authenticates against its local SAM only",
        )

    def mfa_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.registry_int(POLICY_SYSTEM_KEY, "ScForceOption")
        if value is None:
            absent, _source, _raw = self.system.registry_value(POLICY_SYSTEM_KEY, "ScForceOption")
            if absent == ABSENT:
                return ControlEvidence(
                    "MFA_ENABLED", False, source,
                    "Second authentication factor required for interactive login", "authentication",
                    raw, note="no smart-card enforcement policy (ScForceOption) is set",
                )
            return unknown("MFA_ENABLED", "the smart-card enforcement policy could not be read",
                           source, security_meaning="Second authentication factor",
                           category="authentication")
        return ControlEvidence(
            "MFA_ENABLED", value == 1, source,
            "Second authentication factor required for interactive login", "authentication", raw,
        )

    def password_min_length(self) -> ControlEvidence:
        policy, source, raw = self.system.security_policy()
        if "minimumpasswordlength" in policy:
            return ControlEvidence("PASSWORD_MIN_LENGTH", policy["minimumpasswordlength"], source,
                                   "Minimum length enforced for local account passwords",
                                   "authentication", raw)

        accounts, accounts_raw = self.system.net_accounts()
        if accounts:
            match = re.search(r"Minimum password length\s*:\s*(\d+)", accounts)
            if match:
                return ControlEvidence("PASSWORD_MIN_LENGTH", int(match.group(1)), "net accounts",
                                       "Minimum length enforced for local account passwords",
                                       "authentication", match.group(0))

        return unknown("PASSWORD_MIN_LENGTH",
                       "neither the exported security policy nor `net accounts` reported a minimum length",
                       source, security_meaning="Minimum password length", category="authentication")

    def strong_password_policy(self) -> ControlEvidence:
        policy, source, raw = self.system.security_policy()
        if "passwordcomplexity" in policy:
            return ControlEvidence("STRONG_PASSWORD_POLICY", policy["passwordcomplexity"] == 1, source,
                                   "Password complexity enforcement", "authentication", raw)
        return unknown("STRONG_PASSWORD_POLICY",
                       "the local security policy could not be exported (secedit needs administrative rights)",
                       source, security_meaning="Password complexity enforcement",
                       category="authentication")

    def admin_idle_timeout(self) -> ControlEvidence:
        seconds, source, raw = self.system.registry_int(POLICY_SYSTEM_KEY, "InactivityTimeoutSecs")
        if seconds is not None:
            return ControlEvidence("ADMIN_IDLE_TIMEOUT", seconds // 60, source,
                                   "Minutes an idle administrative session is held open",
                                   "session_management", raw)

        milliseconds, rdp_source, rdp_raw = self.system.registry_int(TERMINAL_SERVICES_KEY, "MaxIdleTime")
        if milliseconds is not None and milliseconds > 0:
            return ControlEvidence("ADMIN_IDLE_TIMEOUT", milliseconds // 60000, rdp_source,
                                   "Minutes an idle administrative session is held open",
                                   "session_management", rdp_raw)

        return unknown("ADMIN_IDLE_TIMEOUT",
                       "no interactive-logon inactivity limit and no Remote Desktop idle limit are set",
                       source, security_meaning="Idle administrative session timeout",
                       category="session_management")

    def root_login_via_ssh(self) -> ControlEvidence:
        settings, source, raw = self.system.sshd_settings()
        if "permitrootlogin" in settings:
            declared = settings["permitrootlogin"].split()[0].lower()
            return ControlEvidence(
                "ROOT_LOGIN_VIA_SSH", declared not in {"no", "forced-commands-only"}, source,
                "Direct privileged login permitted over SSH", "authentication",
                f"PermitRootLogin {settings['permitrootlogin']}",
            )

        sshd_running, service_source, service_raw = self.system.service_running("sshd")
        command = "$a = Get-LocalUser -Name 'Administrator' -ErrorAction SilentlyContinue; if ($a) { $a.Enabled } else { '" + ABSENT + "' }"
        administrator = self.system.run(command)

        if sshd_running is None or not administrator.ok or not administrator.text:
            return unknown(
                "ROOT_LOGIN_VIA_SSH",
                "no OpenSSH server configuration is present and the built-in Administrator "
                "account state could not be read",
                source, security_meaning="Direct privileged login over SSH",
                category="authentication",
            )

        if administrator.text.strip() == ABSENT:
            return ControlEvidence(
                "ROOT_LOGIN_VIA_SSH", False, command,
                "Direct privileged login permitted over SSH", "authentication",
                administrator.text,
                note="no built-in Administrator account is present on this host",
            )

        enabled = administrator.text.strip().lower() == "true"
        return ControlEvidence(
            "ROOT_LOGIN_VIA_SSH", bool(sshd_running) and enabled,
            f"{service_source} + Get-LocalUser Administrator",
            "Direct privileged login permitted over SSH", "authentication",
            f"{service_raw}\nAdministrator.Enabled: {administrator.text.strip()}",
            note="Windows has no root account; the enabled built-in Administrator is its equivalent",
        )

    # ------------------------------------------------------------ access control

    def management_access_restricted(self) -> ControlEvidence:
        command = (
            "@(Get-NetFirewallRule -Enabled True -Direction Inbound -ErrorAction SilentlyContinue | "
            "Get-NetFirewallAddressFilter | Where-Object { $_.RemoteAddress -ne 'Any' }).Count"
        )
        result = self.system.run(command)
        trusted, trusted_source, trusted_raw = self._trusted_hosts()

        if not result.ok or not result.text:
            if trusted is None:
                return unknown("MANAGEMENT_ACCESS_RESTRICTED",
                               "neither scoped firewall rules nor the WinRM TrustedHosts list could be read",
                               command, security_meaning="Administrative access limited to known networks",
                               category="access_control")
            return ControlEvidence("MANAGEMENT_ACCESS_RESTRICTED", trusted, trusted_source,
                                   "Administrative access limited to known networks", "access_control",
                                   trusted_raw)

        match = re.search(r"\d+", result.text)
        scoped = int(match.group(0)) if match else 0
        restricted = scoped > 0 or bool(trusted)
        return ControlEvidence(
            "MANAGEMENT_ACCESS_RESTRICTED", restricted, command,
            "Administrative access limited to known networks", "access_control",
            f"{scoped} inbound rule(s) scoped to specific remote addresses\n{trusted_raw}",
            note=None if restricted else "every enabled inbound rule accepts any remote address",
        )

    def _trusted_hosts(self) -> Tuple[Optional[bool], str, str]:
        command = "(Get-Item WSMan:\\localhost\\Client\\TrustedHosts -ErrorAction SilentlyContinue).Value"
        result = self.system.run(command)
        if not result.ok:
            return None, command, result.combined
        return bool(result.text.strip()), command, result.text or "TrustedHosts is empty"

    def trusted_hosts_configured(self) -> ControlEvidence:
        value, source, raw = self._trusted_hosts()
        return _boolean("TRUSTED_HOSTS_CONFIGURED", value, source, raw,
                        "Explicit list of trusted management hosts (WinRM TrustedHosts)",
                        "access_control", "the WinRM client configuration could not be read",
                        note=None if value else "the WinRM TrustedHosts list is empty")

    # ------------------------------------------------------------ network security

    def firewall_enabled(self) -> ControlEvidence:
        profiles, source, raw = self.system.firewall_profiles()
        if not profiles:
            return unknown("FIREWALL_ENABLED", "the firewall profiles could not be read",
                           source, security_meaning="Host firewall is active",
                           category="network_security")
        disabled = [name for name, values in profiles.items() if values["enabled"].lower() != "true"]
        return ControlEvidence(
            "FIREWALL_ENABLED", not disabled, source,
            "Host firewall is active", "network_security", raw,
            note=None if not disabled else f"disabled profile(s): {', '.join(disabled)}",
        )

    def default_deny_policy(self) -> ControlEvidence:
        profiles, source, raw = self.system.firewall_profiles()
        if not profiles:
            return unknown("DEFAULT_DENY_POLICY", "the firewall profiles could not be read",
                           source, security_meaning="Inbound traffic denied unless allowed",
                           category="network_security")
        allowing = [name for name, values in profiles.items() if values["inbound"].lower() != "block"]
        return ControlEvidence(
            "DEFAULT_DENY_POLICY", not allowing, source,
            "Inbound traffic denied unless explicitly allowed", "network_security", raw,
            note=None if not allowing else f"profile(s) not defaulting to Block: {', '.join(allowing)}",
        )

    def firewall_filter_enabled(self) -> ControlEvidence:
        count, source, raw = self.system.firewall_rule_count()
        if count is None:
            return unknown("FIREWALL_FILTER_ENABLED", "the firewall rule list could not be read",
                           source, security_meaning="Packet filter rules applied to traffic",
                           category="network_security")
        return ControlEvidence("FIREWALL_FILTER_ENABLED", count > 0, source,
                               "Packet filter rules applied to traffic", "network_security", raw,
                               note=f"{count} enabled firewall rule(s)")

    def acl_enabled(self) -> ControlEvidence:
        count, source, raw = self.system.firewall_rule_count()
        if count is None:
            return unknown("ACL_ENABLED", "the firewall rule list could not be read",
                           source, security_meaning="Access control lists restrict traffic",
                           category="network_security")
        return ControlEvidence("ACL_ENABLED", count > 0, source,
                               "Access control lists restrict traffic", "network_security", raw,
                               note=f"read from the Windows firewall: {count} enabled rule(s)")

    def cdp_enabled(self) -> ControlEvidence:
        command = (
            "@(Get-NetAdapterBinding -ComponentID 'ms_lldp' -ErrorAction SilentlyContinue | "
            "Where-Object Enabled).Count"
        )
        result = self.system.run(command)
        if not result.ok or not result.text:
            return unknown("CDP_ENABLED", "the LLDP protocol binding could not be read",
                           command, security_meaning="Layer-2 neighbour discovery advertising this host",
                           category="network_security")
        match = re.search(r"\d+", result.text)
        bound = int(match.group(0)) if match else 0
        return ControlEvidence(
            "CDP_ENABLED", bound > 0, command,
            "Layer-2 neighbour discovery advertising this host", "network_security", result.text,
            note="Windows has no CDP stack; the LLDP binding is its equivalent",
        )

    def proxy_arp_enabled(self) -> ControlEvidence:
        return unknown(
            "PROXY_ARP_ENABLED",
            "Windows exposes no proxy-ARP setting for a host network interface",
            security_meaning="Host answers ARP for addresses it does not own",
            category="network_security",
        )

    def ip_source_routing_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.registry_int(TCPIP_PARAMETERS_KEY, "DisableIPSourceRouting")
        if value is None:
            absent, _source, _raw = self.system.registry_value(TCPIP_PARAMETERS_KEY, "DisableIPSourceRouting")
            if absent == ABSENT:
                return ControlEvidence(
                    "IP_SOURCE_ROUTING_ENABLED", True, source,
                    "Host accepts source-routed packets", "network_security", raw,
                    note="DisableIPSourceRouting is unset, so source routing is not blocked by policy",
                )
            return unknown("IP_SOURCE_ROUTING_ENABLED", "the TCP/IP parameter could not be read",
                           source, security_meaning="Host accepts source-routed packets",
                           category="network_security")
        # 2 = drop every source-routed packet; 0 and 1 still forward or accept them.
        return ControlEvidence(
            "IP_SOURCE_ROUTING_ENABLED", value != 2, source,
            "Host accepts source-routed packets", "network_security", raw,
            note=f"DisableIPSourceRouting = {value}",
        )

    def icmp_redirects_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.registry_int(TCPIP_PARAMETERS_KEY, "EnableICMPRedirect")
        if value is None:
            absent, _source, _raw = self.system.registry_value(TCPIP_PARAMETERS_KEY, "EnableICMPRedirect")
            if absent == ABSENT:
                return ControlEvidence(
                    "ICMP_REDIRECTS_ENABLED", True, source,
                    "Host accepts ICMP redirect messages", "network_security", raw,
                    note="EnableICMPRedirect is unset, and Windows honours ICMP redirects by default",
                )
            return unknown("ICMP_REDIRECTS_ENABLED", "the TCP/IP parameter could not be read",
                           source, security_meaning="Host accepts ICMP redirect messages",
                           category="network_security")
        return ControlEvidence("ICMP_REDIRECTS_ENABLED", value != 0, source,
                               "Host accepts ICMP redirect messages", "network_security", raw)

    def unused_interfaces_disabled(self) -> ControlEvidence:
        command = (
            "Get-NetAdapter -ErrorAction SilentlyContinue | "
            "ForEach-Object { \"$($_.Name)|$($_.Status)\" }"
        )
        result = self.system.run(command)
        if not result.ok or not result.text:
            return unknown("UNUSED_INTERFACES_DISABLED", "the adapter list could not be read",
                           command, security_meaning="Interfaces not in use are disabled",
                           category="network_security")

        idle = [
            line.split("|")[0]
            for line in result.text.splitlines()
            if "|" in line and line.split("|")[1].strip().lower() == "disconnected"
        ]
        return ControlEvidence(
            "UNUSED_INTERFACES_DISABLED", not idle, command,
            "Interfaces not in use are disabled", "network_security", result.text,
            note=None if not idle else f"enabled but disconnected: {', '.join(idle)}",
        )

    # ------------------------------------------------------------ logging

    def logging_enabled(self) -> ControlEvidence:
        running, source, raw = self.system.service_running("EventLog")
        return _boolean("LOGGING_ENABLED", running, source, raw,
                        "Windows Event Log service is running", "logging",
                        "the service list could not be read")

    def remote_syslog_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.registry_value(EVENT_FORWARDING_KEY, "1")
        forwarder, forwarder_source, forwarder_raw = self.system.service_running(
            "nxlog", "winlogbeat", "SplunkForwarder", "AzureMonitorAgent"
        )

        if value is None and forwarder is None:
            return unknown("REMOTE_SYSLOG_ENABLED",
                           "neither the event-forwarding policy nor the forwarder services could be read",
                           source, security_meaning="Logs are forwarded to a central collector",
                           category="logging")

        subscribed = value is not None and value != ABSENT
        value_bool = subscribed or bool(forwarder)
        return ControlEvidence(
            "REMOTE_SYSLOG_ENABLED", value_bool,
            source if subscribed else forwarder_source or source,
            "Logs are forwarded to a central collector", "logging",
            raw if subscribed else forwarder_raw,
            note=None if value_bool else "no WEF subscription manager and no log forwarder service is running",
        )

    def configuration_change_logging(self) -> ControlEvidence:
        for subcategory in ("Audit Policy Change", "Registry"):
            output, source, raw = self.system.auditpol(subcategory)
            if output is None:
                continue
            match = re.search(r"(No Auditing|Success and Failure|Success|Failure)", output)
            if match:
                return ControlEvidence(
                    "CONFIGURATION_CHANGE_LOGGING", match.group(1) != "No Auditing", source,
                    "Configuration changes are audited", "logging", raw,
                    note=f"{subcategory}: {match.group(1)}",
                )

        return unknown("CONFIGURATION_CHANGE_LOGGING",
                       "auditpol did not return a policy (it needs administrative rights)",
                       'auditpol /get /subcategory:"Audit Policy Change"',
                       security_meaning="Configuration changes are audited", category="logging")

    def utm_logging_enabled(self) -> ControlEvidence:
        return unknown(
            "UTM_LOGGING_ENABLED",
            "a Windows host runs no unified threat management engine to log",
            security_meaning="UTM inspection logging", category="logging",
        )

    # ------------------------------------------------------------ time and updates

    def ntp_enabled(self) -> ControlEvidence:
        running, source, raw = self.system.service_running("W32Time")
        if running:
            status = self.system.run("w32tm /query /status")
            if status.ok and status.text:
                synchronised = not re.search(r"unsynchronized|not been synchronized", status.text, re.IGNORECASE)
                return ControlEvidence(
                    "NTP_ENABLED", synchronised, "w32tm /query /status",
                    "Time is synchronised from a time source", "time_security", status.text,
                )
        return _boolean("NTP_ENABLED", running, source, raw,
                        "Time is synchronised from a time source", "time_security",
                        "the Windows Time service state could not be read")

    def ntp_authentication_enabled(self) -> ControlEvidence:
        source_result = self.system.run("w32tm /query /source")
        type_value, type_source, type_raw = self.system.registry_value(
            r"HKLM:\SYSTEM\CurrentControlSet\Services\W32Time\Parameters", "Type"
        )

        if type_value is not None and type_value != ABSENT:
            # NT5DS synchronises up the domain hierarchy, which is authenticated by
            # Kerberos; NTP/AllSync point at a plain, unauthenticated time server.
            domain_hierarchy = type_value.strip().upper() == "NT5DS"
            return ControlEvidence(
                "NTP_AUTHENTICATION_ENABLED", domain_hierarchy, type_source,
                "Time source is cryptographically authenticated", "time_security",
                f"Type = {type_value.strip()}\n{source_result.text}",
                note=None if domain_hierarchy else f"time is taken from an unauthenticated source ({type_value.strip()})",
            )

        return unknown("NTP_AUTHENTICATION_ENABLED",
                       "the Windows Time provider type could not be read",
                       type_source, security_meaning="Time source authentication",
                       category="time_security")

    def firmware_auto_update_enabled(self) -> ControlEvidence:
        no_auto, source, raw = self.system.registry_int(WINDOWS_UPDATE_AU_KEY, "NoAutoUpdate")
        if no_auto is not None:
            return ControlEvidence("FIRMWARE_AUTO_UPDATE_ENABLED", no_auto == 0, source,
                                   "Updates are installed automatically", "system_security", raw)

        options, options_source, options_raw = self.system.registry_int(WINDOWS_UPDATE_AU_KEY, "AUOptions")
        if options is not None:
            # 4 = download and install on a schedule; 3 = download, notify to install.
            return ControlEvidence("FIRMWARE_AUTO_UPDATE_ENABLED", options >= 4, options_source,
                                   "Updates are installed automatically", "system_security", options_raw,
                                   note=f"AUOptions = {options}")

        running, service_source, service_raw = self.system.service_running("wuauserv")
        if running is None:
            return unknown("FIRMWARE_AUTO_UPDATE_ENABLED",
                           "no Windows Update policy is set and the update service state could not be read",
                           source, security_meaning="Automatic update installation",
                           category="system_security")
        return ControlEvidence(
            "FIRMWARE_AUTO_UPDATE_ENABLED", running, service_source,
            "Updates are installed automatically", "system_security", service_raw,
            note="no Automatic Updates policy is set; reported from the Windows Update service state",
        )

    # ------------------------------------------------------------ monitoring

    def snmp_enabled(self) -> ControlEvidence:
        running, source, raw = self.system.service_running("SNMP")
        if running:
            return _boolean("SNMP_ENABLED", True, source, raw,
                            "SNMP agent exposed for monitoring", "monitoring")

        listening, port_source, port_raw = self.system.port_open(161)
        if listening is None:
            return _boolean("SNMP_ENABLED", running, source, raw,
                            "SNMP agent exposed for monitoring", "monitoring",
                            "neither the service list nor the listening ports could be read")
        return _boolean("SNMP_ENABLED", bool(running) or listening, port_source, port_raw,
                        "SNMP agent exposed for monitoring", "monitoring")


# Canonical control -> probe method, mirroring LINUX_PROBES.
WINDOWS_PROBES: Dict[str, str] = {
    "SSH_ENABLED": "ssh_enabled",
    "SSH_VERSION": "ssh_version",
    "TELNET_ENABLED": "telnet_enabled",
    "HTTP_MANAGEMENT_ENABLED": "http_management_enabled",
    "HTTPS_MANAGEMENT_ENABLED": "https_management_enabled",
    "ADMIN_HTTPS_REDIRECT": "admin_https_redirect",
    "AAA_ENABLED": "aaa_enabled",
    "MFA_ENABLED": "mfa_enabled",
    "PASSWORD_MIN_LENGTH": "password_min_length",
    "STRONG_PASSWORD_POLICY": "strong_password_policy",
    "ADMIN_IDLE_TIMEOUT": "admin_idle_timeout",
    "ROOT_LOGIN_VIA_SSH": "root_login_via_ssh",
    "MANAGEMENT_ACCESS_RESTRICTED": "management_access_restricted",
    "TRUSTED_HOSTS_CONFIGURED": "trusted_hosts_configured",
    "FIREWALL_ENABLED": "firewall_enabled",
    "DEFAULT_DENY_POLICY": "default_deny_policy",
    "FIREWALL_FILTER_ENABLED": "firewall_filter_enabled",
    "ACL_ENABLED": "acl_enabled",
    "CDP_ENABLED": "cdp_enabled",
    "PROXY_ARP_ENABLED": "proxy_arp_enabled",
    "IP_SOURCE_ROUTING_ENABLED": "ip_source_routing_enabled",
    "ICMP_REDIRECTS_ENABLED": "icmp_redirects_enabled",
    "UNUSED_INTERFACES_DISABLED": "unused_interfaces_disabled",
    "LOGGING_ENABLED": "logging_enabled",
    "REMOTE_SYSLOG_ENABLED": "remote_syslog_enabled",
    "CONFIGURATION_CHANGE_LOGGING": "configuration_change_logging",
    "UTM_LOGGING_ENABLED": "utm_logging_enabled",
    "NTP_ENABLED": "ntp_enabled",
    "NTP_AUTHENTICATION_ENABLED": "ntp_authentication_enabled",
    "FIRMWARE_AUTO_UPDATE_ENABLED": "firmware_auto_update_enabled",
    "SNMP_ENABLED": "snmp_enabled",
}


class WindowsCollector(BaseCollector):
    """Collects real security evidence from a Windows host."""

    os_family = OS_FAMILY

    def collect(self, device: Any) -> RawConfiguration:
        from app.services.collectors.os_collector import collect_os_evidence

        return collect_os_evidence(
            device=device,
            os_family=OS_FAMILY,
            probe_class=WindowsProbes,
            probe_map=WINDOWS_PROBES,
            system_class=_WindowsSystem,
        )
