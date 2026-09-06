"""Linux security-posture collector.

Reads the *actual* state of a Linux host with ordinary Linux facilities - sshd's
effective configuration, systemd unit states, PAM and login.defs, kernel parameters via
sysctl, the running packet filter, auditd, chrony/ntp and the update timers - and reports
one :class:`~app.services.collectors.os_evidence.ControlEvidence` per canonical control.

Nothing here is invented: a control is answered only from command output or file
contents, and anything the host will not reveal (a tool that is absent, a file that is
unreadable) is reported unknown with the reason attached.
"""

import logging
import re
from typing import Any, Dict, Optional, Set, Tuple

from app.services.collectors.base import BaseCollector, RawConfiguration
from app.services.collectors.os_evidence import ControlEvidence, unknown
from app.services.collectors.os_runner import CommandResult, CommandRunner

logger = logging.getLogger(__name__)

OS_FAMILY = "linux"

SSHD_CONFIG_PATHS = "/etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf"
PAM_AUTH_PATHS = "/etc/pam.d/sshd /etc/pam.d/common-auth /etc/pam.d/system-auth /etc/pam.d/password-auth"
PAM_PASSWORD_PATHS = "/etc/pam.d/common-password /etc/pam.d/system-auth /etc/pam.d/password-auth"
PWQUALITY_PATHS = "/etc/security/pwquality.conf /etc/security/pwquality.conf.d/*.conf"
RSYSLOG_PATHS = "/etc/rsyslog.conf /etc/rsyslog.d/*.conf"
SYSLOG_NG_PATHS = "/etc/syslog-ng/syslog-ng.conf /etc/syslog-ng/conf.d/*.conf"
TIME_SYNC_PATHS = "/etc/chrony/chrony.conf /etc/chrony.conf /etc/ntp.conf /etc/ntpsec/ntp.conf"

HTTP_MANAGEMENT_PORTS = (80, 8080, 8000)
HTTPS_MANAGEMENT_PORTS = (443, 8443)


class _LinuxSystem:
    """Cached, failure-tolerant access to one Linux host."""

    def __init__(self, runner: CommandRunner):
        self.runner = runner
        self._results: Dict[str, CommandResult] = {}

    def run(self, command: str) -> CommandResult:
        if command not in self._results:
            self._results[command] = self.runner.run(command)
        return self._results[command]

    def first_ok(self, *commands: str) -> Optional[CommandResult]:
        """First command that exits 0 with output, or ``None`` if none did."""
        for command in commands:
            result = self.run(command)
            if result.ok and result.text:
                return result
        return None

    def read(self, paths: str) -> CommandResult:
        """Concatenate config files, tolerating the ones that do not exist."""
        return self.run(f"cat {paths} 2>/dev/null")

    def has_tool(self, tool: str) -> bool:
        return self.run(f"command -v {tool}").ok

    # ---------------------------------------------------------------- sshd

    def sshd_settings(self) -> Tuple[Dict[str, str], Optional[str], str]:
        """sshd's effective settings, from ``sshd -T`` when permitted, else its config."""
        effective = self.run("sshd -T 2>/dev/null")
        if effective.ok and effective.text:
            return self._parse_sshd(effective.text), "sshd -T", effective.text

        declared = self.read(SSHD_CONFIG_PATHS)
        if declared.text:
            return self._parse_sshd(declared.text), SSHD_CONFIG_PATHS, declared.text

        return {}, None, ""

    @staticmethod
    def _parse_sshd(text: str) -> Dict[str, str]:
        settings: Dict[str, str] = {}
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) == 2:
                # Last occurrence wins for `sshd -T`; for a config file the first does,
                # so only fill a keyword once from a declared config.
                settings.setdefault(parts[0].lower(), parts[1].strip())
        return settings

    # ---------------------------------------------------------------- services

    def service_state(self, *units: str) -> Tuple[Optional[bool], Optional[str], str]:
        """Whether any of ``units`` is active. ``None`` when systemd cannot be queried."""
        if not self.has_tool("systemctl"):
            return None, None, ""

        command = f"systemctl is-active {' '.join(units)}"
        result = self.run(command)
        states = result.combined.split()
        if not states:
            return None, command, result.combined
        return ("active" in states), command, result.combined

    # ---------------------------------------------------------------- network

    def listening_ports(self) -> Tuple[Optional[Set[int]], Optional[str], str]:
        """TCP/UDP ports in LISTEN state, or ``None`` when no socket tool is available."""
        for command in ("ss -H -lntu", "netstat -lntu"):
            result = self.run(command)
            if not result.ok:
                continue
            # The local-address column carries the port after the last ':' or '.'.
            ports: Set[int] = set()
            for line in result.stdout.splitlines():
                columns = line.split()
                for column in columns:
                    match = re.match(r"^.*[:.](\d{1,5})$", column)
                    if match and 0 < int(match.group(1)) <= 65535:
                        ports.add(int(match.group(1)))
                        break
            return ports, command, result.stdout
        return None, None, ""

    def port_open(self, *ports: int) -> Tuple[Optional[bool], Optional[str], str]:
        listening, source, raw = self.listening_ports()
        if listening is None:
            return None, source, raw
        matched = sorted(set(ports) & listening)
        return bool(matched), source, f"listening ports matched: {matched or 'none'}"

    def sysctl(self, key: str) -> Tuple[Optional[int], str, str]:
        command = f"sysctl -n {key} 2>/dev/null || cat /proc/sys/{key.replace('.', '/')} 2>/dev/null"
        result = self.run(command)
        match = re.search(r"-?\d+", result.text)
        if not match:
            return None, f"sysctl {key}", result.combined
        return int(match.group(0)), f"sysctl {key}", result.text

    # ---------------------------------------------------------------- packet filter

    def firewall(self) -> Tuple[Optional[bool], Optional[bool], Optional[int], Optional[str], str]:
        """(enabled, default-deny inbound, rule count, source, raw output).

        Checks ufw, firewalld, nftables and iptables in that order and reports from the
        first one that answers, which is how the host itself resolves them in practice.
        """
        ufw = self.run("ufw status verbose 2>/dev/null")
        if ufw.ok and "status:" in ufw.text.lower():
            active = "status: active" in ufw.text.lower()
            deny = bool(re.search(r"default:\s*deny\s*\(incoming\)", ufw.text, re.IGNORECASE))
            rules = len(re.findall(r"^\S+\s+(ALLOW|DENY|REJECT|LIMIT)\b", ufw.text, re.MULTILINE))
            return active, deny, rules, "ufw status verbose", ufw.text

        state = self.run("firewall-cmd --state 2>/dev/null")
        if state.text:
            active = state.text.strip() == "running"
            target = self.run(
                "firewall-cmd --permanent --zone=$(firewall-cmd --get-default-zone) --get-target 2>/dev/null"
            )
            deny = target.text.strip() in {"%%REJECT%%", "DROP", "default"} if target.text else None
            rules = self.run("firewall-cmd --list-all 2>/dev/null")
            count = len(re.findall(r"^\s+(rule|port|service)s?:\s*\S", rules.stdout, re.MULTILINE)) or None
            return active, deny, count, "firewall-cmd --state / --get-target", f"{state.text}\n{target.text}"

        nft = self.run("nft list ruleset 2>/dev/null")
        if nft.ok and nft.text:
            rules = len(re.findall(r"^\s+(ip|tcp|udp|ct|iif|oif|meta)\b", nft.stdout, re.MULTILINE))
            deny = bool(re.search(r"type filter hook input[^}]*policy drop", nft.stdout, re.IGNORECASE))
            return True, deny, rules, "nft list ruleset", nft.stdout

        iptables = self.run("iptables -S 2>/dev/null")
        if iptables.ok and iptables.text:
            rules = len(re.findall(r"^-A\s", iptables.stdout, re.MULTILINE))
            input_policy = re.search(r"^-P INPUT (\S+)", iptables.stdout, re.MULTILINE)
            deny = input_policy.group(1).upper() in {"DROP", "REJECT"} if input_policy else None
            return bool(rules) or bool(deny), deny, rules, "iptables -S", iptables.stdout

        return None, None, None, None, ""


def _boolean(
    name: str,
    value: Optional[bool],
    source: Optional[str],
    raw: str,
    meaning: str,
    category: str,
    reason: str = "the host did not return a readable answer",
) -> ControlEvidence:
    """Boolean evidence, or an unknown carrying ``reason`` when the probe came up empty."""
    if value is None:
        return unknown(name, reason, source, security_meaning=meaning, category=category)
    return ControlEvidence(
        canonical_name=name,
        value=bool(value),
        source_field=source,
        security_meaning=meaning,
        category=category,
        raw_output=raw,
    )


class LinuxProbes:
    """One method per canonical control, each answering only from observed state."""

    def __init__(self, system: _LinuxSystem):
        self.system = system

    # ------------------------------------------------------------ remote management

    def ssh_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state("ssh", "sshd", "ssh.socket")
        if active is None:
            active, source, raw = self.system.port_open(22)
        return _boolean(
            "SSH_ENABLED", active, source, raw,
            "SSH daemon available for encrypted administration", "remote_management",
            "neither systemd nor a socket listing could be read",
        )

    def ssh_version(self) -> ControlEvidence:
        settings, source, raw = self.system.sshd_settings()
        if "protocol" in settings:
            match = re.search(r"\d+", settings["protocol"])
            if match:
                return ControlEvidence(
                    "SSH_VERSION", int(match.group(0)), source,
                    "SSH protocol version accepted by the daemon", "remote_management", raw,
                )

        banner = self.system.run("ssh -V 2>&1")
        match = re.search(r"OpenSSH_(\d+)\.(\d+)", banner.combined)
        if match:
            major, minor = int(match.group(1)), int(match.group(2))
            # OpenSSH removed the SSHv1 protocol in 7.4; from there on the daemon speaks
            # SSHv2 only, so the running version is what determines the answer.
            if (major, minor) >= (7, 4):
                return ControlEvidence(
                    "SSH_VERSION", 2, "ssh -V",
                    "SSH protocol version accepted by the daemon", "remote_management",
                    banner.combined,
                    note=f"OpenSSH {major}.{minor} supports SSHv2 only (SSHv1 removed in 7.4)",
                )
            return unknown(
                "SSH_VERSION",
                f"OpenSSH {major}.{minor} predates the SSHv1 removal and declares no Protocol option",
                "ssh -V", security_meaning="SSH protocol version", category="remote_management",
            )

        return unknown(
            "SSH_VERSION", "no sshd configuration or OpenSSH version banner was readable",
            source or "ssh -V", security_meaning="SSH protocol version", category="remote_management",
        )

    def telnet_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state(
            "telnet.socket", "telnetd", "inetd", "xinetd", "openbsd-inetd"
        )
        if active:
            return _boolean("TELNET_ENABLED", True, source, raw,
                            "Cleartext Telnet service", "remote_management")

        listening, port_source, port_raw = self.system.port_open(23)
        if listening is None:
            return _boolean("TELNET_ENABLED", active, source, raw,
                            "Cleartext Telnet service", "remote_management",
                            "no service manager or socket listing could be read")
        return _boolean("TELNET_ENABLED", listening, port_source, port_raw,
                        "Cleartext Telnet service", "remote_management")

    def http_management_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.port_open(*HTTP_MANAGEMENT_PORTS)
        return _boolean("HTTP_MANAGEMENT_ENABLED", value, source, raw,
                        "Unencrypted HTTP service listening for management traffic",
                        "remote_management", "no socket listing could be read")

    def https_management_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.port_open(*HTTPS_MANAGEMENT_PORTS)
        return _boolean("HTTPS_MANAGEMENT_ENABLED", value, source, raw,
                        "TLS-protected HTTPS service listening for management traffic",
                        "remote_management", "no socket listing could be read")

    def admin_https_redirect(self) -> ControlEvidence:
        return unknown(
            "ADMIN_HTTPS_REDIRECT",
            "a Linux host has no built-in administrative web console to redirect",
            security_meaning="Administrative web console forces HTTPS", category="remote_management",
        )

    # ------------------------------------------------------------ authentication

    def aaa_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state("sssd", "winbind", "nslcd")
        if active:
            return _boolean("AAA_ENABLED", True, source, raw,
                            "Centralised authentication, authorization and accounting",
                            "authentication")

        nsswitch = self.system.read("/etc/nsswitch.conf")
        if re.search(r"^\s*passwd:.*\b(sss|ldap|winbind|nis)\b", nsswitch.stdout, re.MULTILINE):
            return ControlEvidence(
                "AAA_ENABLED", True, "/etc/nsswitch.conf",
                "Centralised authentication, authorization and accounting", "authentication",
                nsswitch.text,
            )

        pam = self.system.read(PAM_AUTH_PATHS)
        if pam.text:
            central = re.search(r"pam_(sss|ldap|krb5|radius|tacplus)\.so", pam.stdout)
            return ControlEvidence(
                "AAA_ENABLED", bool(central), PAM_AUTH_PATHS,
                "Centralised authentication, authorization and accounting", "authentication",
                pam.text,
                note=None if central else "only local PAM modules are stacked for authentication",
            )

        return unknown("AAA_ENABLED", "neither the PAM stack nor nsswitch.conf was readable",
                       PAM_AUTH_PATHS, security_meaning="Centralised AAA", category="authentication")

    def mfa_enabled(self) -> ControlEvidence:
        pam = self.system.read(PAM_AUTH_PATHS)
        settings, sshd_source, sshd_raw = self.system.sshd_settings()
        methods = settings.get("authenticationmethods", "")

        if pam.text:
            module = re.search(
                r"pam_(google_authenticator|oath|u2f|yubico|duo|radius|sss_otp)\.so", pam.stdout
            )
            # Two factors are also expressed as `publickey,keyboard-interactive` in sshd.
            chained = bool(re.search(r"\S+,\S+", methods))
            value = bool(module) or chained
            return ControlEvidence(
                "MFA_ENABLED", value,
                PAM_AUTH_PATHS if module else (sshd_source or PAM_AUTH_PATHS),
                "Second authentication factor required for interactive login",
                "authentication",
                pam.text if module else (sshd_raw or pam.text),
                note=None if value else "no OTP/U2F PAM module and no chained sshd authentication methods",
            )

        if methods:
            chained = bool(re.search(r"\S+,\S+", methods))
            return ControlEvidence(
                "MFA_ENABLED", chained, sshd_source,
                "Second authentication factor required for interactive login",
                "authentication", f"AuthenticationMethods {methods}",
            )

        return unknown("MFA_ENABLED", "the PAM stack could not be read",
                       PAM_AUTH_PATHS, security_meaning="Second authentication factor",
                       category="authentication")

    def _pwquality(self) -> Tuple[Dict[str, int], Optional[str], str]:
        """Numeric pwquality/cracklib settings, wherever this distribution keeps them."""
        conf = self.system.read(PWQUALITY_PATHS)
        settings: Dict[str, int] = {}
        source: Optional[str] = None
        raw = ""

        if conf.text:
            source, raw = PWQUALITY_PATHS, conf.text
            for key, value in re.findall(r"^\s*([a-z_]+)\s*=\s*(-?\d+)", conf.stdout, re.MULTILINE):
                settings[key.lower()] = int(value)

        pam = self.system.read(PAM_PASSWORD_PATHS)
        if pam.text:
            module = re.search(r"pam_(pwquality|cracklib)\.so(.*)$", pam.stdout, re.MULTILINE)
            if module:
                raw = raw or pam.text
                source = source or PAM_PASSWORD_PATHS
                for key, value in re.findall(r"\b([a-z_]+)=(-?\d+)", module.group(2)):
                    settings.setdefault(key.lower(), int(value))

        return settings, source, raw

    def password_min_length(self) -> ControlEvidence:
        settings, source, raw = self._pwquality()
        if "minlen" in settings:
            return ControlEvidence(
                "PASSWORD_MIN_LENGTH", settings["minlen"], source,
                "Minimum length enforced for local account passwords", "authentication", raw,
            )

        login_defs = self.system.read("/etc/login.defs")
        match = re.search(r"^\s*PASS_MIN_LEN\s+(\d+)", login_defs.stdout, re.MULTILINE)
        if match:
            return ControlEvidence(
                "PASSWORD_MIN_LENGTH", int(match.group(1)), "/etc/login.defs",
                "Minimum length enforced for local account passwords", "authentication",
                match.group(0),
            )

        return unknown(
            "PASSWORD_MIN_LENGTH",
            "no minlen in pwquality/PAM and no PASS_MIN_LEN in login.defs",
            PWQUALITY_PATHS, security_meaning="Minimum password length", category="authentication",
        )

    def strong_password_policy(self) -> ControlEvidence:
        settings, source, raw = self._pwquality()
        if not settings and not source:
            return unknown(
                "STRONG_PASSWORD_POLICY",
                "no pwquality/cracklib configuration was readable",
                PWQUALITY_PATHS, security_meaning="Password complexity enforcement",
                category="authentication",
            )

        classes = settings.get("minclass", 0)
        credits = [settings.get(key, 0) for key in ("dcredit", "ucredit", "lcredit", "ocredit")]
        complexity = classes >= 3 or any(value < 0 for value in credits)
        return ControlEvidence(
            "STRONG_PASSWORD_POLICY", bool(complexity), source,
            "Password complexity enforcement (character classes required)", "authentication", raw,
            note=None if complexity else "no minclass>=3 and no negative credit requirements are set",
        )

    def admin_idle_timeout(self) -> ControlEvidence:
        settings, source, raw = self.system.sshd_settings()
        interval = settings.get("clientaliveinterval")
        count = settings.get("clientalivecountmax")
        if interval and interval.isdigit() and int(interval) > 0:
            countmax = int(count) if count and count.isdigit() else 3
            minutes = (int(interval) * max(countmax, 1)) // 60
            return ControlEvidence(
                "ADMIN_IDLE_TIMEOUT", minutes, source,
                "Minutes an idle administrative session is held open", "session_management",
                f"ClientAliveInterval {interval} x ClientAliveCountMax {countmax}",
            )

        profile = self.system.run("cat /etc/profile /etc/profile.d/*.sh 2>/dev/null")
        match = re.search(r"^\s*(?:export\s+)?TMOUT=(\d+)", profile.stdout, re.MULTILINE)
        if match:
            return ControlEvidence(
                "ADMIN_IDLE_TIMEOUT", int(match.group(1)) // 60, "/etc/profile TMOUT",
                "Minutes an idle administrative session is held open", "session_management",
                match.group(0),
            )

        return unknown(
            "ADMIN_IDLE_TIMEOUT",
            "sshd declares no ClientAliveInterval and no shell TMOUT is set, so no idle "
            "timeout is enforced by a readable setting"
            if settings or profile.text
            else "neither sshd's configuration nor /etc/profile could be read",
            source, security_meaning="Idle administrative session timeout",
            category="session_management",
        )

    def root_login_via_ssh(self) -> ControlEvidence:
        settings, source, raw = self.system.sshd_settings()
        if "permitrootlogin" in settings:
            declared = settings["permitrootlogin"].split()[0].lower()
            permitted = declared not in {"no", "forced-commands-only"}
            note = None
            if declared == "prohibit-password":
                note = "root may log in over SSH with a key (password authentication refused)"
            return ControlEvidence(
                "ROOT_LOGIN_VIA_SSH", permitted, source,
                "Direct root login permitted over SSH", "authentication",
                f"PermitRootLogin {settings['permitrootlogin']}", note=note,
            )
        reason = (
            "PermitRootLogin is not declared in the readable configuration, and `sshd -T` "
            "(which reports the compiled-in default) needs root"
            if settings
            else "sshd's configuration could not be read"
        )
        return unknown(
            "ROOT_LOGIN_VIA_SSH", reason,
            source or SSHD_CONFIG_PATHS, security_meaning="Direct root login over SSH",
            category="authentication",
        )

    # ------------------------------------------------------------ access control

    def management_access_restricted(self) -> ControlEvidence:
        settings, source, raw = self.system.sshd_settings()
        allow_lists = [key for key in ("allowusers", "allowgroups", "denyusers", "denygroups") if key in settings]
        listen = settings.get("listenaddress", "")
        bound = bool(listen) and not re.match(r"^(0\.0\.0\.0|::)\b", listen.strip())

        hosts_allow = self.system.read("/etc/hosts.allow")
        gated = bool(re.search(r"^\s*[^#\s]+\s*:", hosts_allow.stdout, re.MULTILINE))

        if not settings and not hosts_allow.text:
            return unknown(
                "MANAGEMENT_ACCESS_RESTRICTED",
                "neither sshd's configuration nor /etc/hosts.allow was readable",
                source or SSHD_CONFIG_PATHS,
                security_meaning="Administrative access limited to known users or networks",
                category="access_control",
            )

        restricted = bool(allow_lists) or bound or gated
        detail = ", ".join(
            filter(None, [
                f"sshd: {', '.join(allow_lists)}" if allow_lists else "",
                f"ListenAddress {listen}" if bound else "",
                "hosts.allow rules present" if gated else "",
            ])
        )
        return ControlEvidence(
            "MANAGEMENT_ACCESS_RESTRICTED", restricted, source or "/etc/hosts.allow",
            "Administrative access limited to known users or networks", "access_control",
            detail or raw,
            note=None if restricted else "sshd accepts every user from every address and hosts.allow is empty",
        )

    def trusted_hosts_configured(self) -> ControlEvidence:
        hosts_allow = self.system.read("/etc/hosts.allow")
        settings, sshd_source, _raw = self.system.sshd_settings()
        match_blocks = "match" in settings or bool(
            re.search(r"^\s*Match\s+Address", self.system.read(SSHD_CONFIG_PATHS).stdout, re.IGNORECASE | re.MULTILINE)
        )
        entries = re.findall(r"^\s*[^#\s]+\s*:.*$", hosts_allow.stdout, re.MULTILINE)

        if not hosts_allow.text and not settings:
            return unknown(
                "TRUSTED_HOSTS_CONFIGURED",
                "neither /etc/hosts.allow nor sshd's configuration was readable",
                "/etc/hosts.allow", security_meaning="Explicit list of trusted management hosts",
                category="access_control",
            )

        value = bool(entries) or match_blocks
        return ControlEvidence(
            "TRUSTED_HOSTS_CONFIGURED", value, "/etc/hosts.allow" if entries else (sshd_source or "/etc/hosts.allow"),
            "Explicit list of trusted management hosts", "access_control",
            "\n".join(entries) if entries else "sshd Match Address block present" if match_blocks else "no entries",
            note=None if value else "no TCP-wrapper entries and no sshd Match Address restrictions",
        )

    # ------------------------------------------------------------ network security

    def firewall_enabled(self) -> ControlEvidence:
        enabled, _deny, _rules, source, raw = self.system.firewall()
        return _boolean("FIREWALL_ENABLED", enabled, source, raw,
                        "Host packet filter is active", "network_security",
                        "no ufw, firewalld, nftables or iptables state could be read")

    def default_deny_policy(self) -> ControlEvidence:
        _enabled, deny, _rules, source, raw = self.system.firewall()
        return _boolean("DEFAULT_DENY_POLICY", deny, source, raw,
                        "Inbound traffic is denied unless explicitly allowed", "network_security",
                        "the active packet filter did not report a default inbound policy")

    def firewall_filter_enabled(self) -> ControlEvidence:
        _enabled, _deny, rules, source, raw = self.system.firewall()
        if rules is None:
            return unknown("FIREWALL_FILTER_ENABLED",
                           "the active packet filter did not report a rule list",
                           source, security_meaning="Packet filter rules applied to traffic",
                           category="network_security")
        return ControlEvidence(
            "FIREWALL_FILTER_ENABLED", rules > 0, source,
            "Packet filter rules applied to traffic", "network_security", raw,
            note=f"{rules} filter rule(s) loaded",
        )

    def acl_enabled(self) -> ControlEvidence:
        _enabled, _deny, rules, source, raw = self.system.firewall()
        if rules is None:
            return unknown("ACL_ENABLED", "the active packet filter did not report a rule list",
                           source, security_meaning="Access control lists restrict traffic",
                           category="network_security")
        return ControlEvidence(
            "ACL_ENABLED", rules > 0, source,
            "Access control lists restrict traffic", "network_security", raw,
            note=f"read from the host packet filter: {rules} rule(s) loaded",
        )

    def cdp_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state("lldpd", "lldpad", "cdpd")
        meaning = "Layer-2 neighbour discovery agent advertising this host"
        if active is None:
            return unknown("CDP_ENABLED", "systemd could not be queried for a discovery agent",
                           source, security_meaning=meaning, category="network_security")
        return ControlEvidence(
            "CDP_ENABLED", active, source, meaning, "network_security", raw,
            note="Linux runs no CDP daemon; the LLDP/CDP agents are what advertise this host",
        )

    def proxy_arp_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.sysctl("net.ipv4.conf.all.proxy_arp")
        return _boolean("PROXY_ARP_ENABLED", None if value is None else value > 0, source, raw,
                        "Kernel answers ARP for addresses it does not own", "network_security",
                        "the kernel parameter could not be read")

    def ip_source_routing_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.sysctl("net.ipv4.conf.all.accept_source_route")
        return _boolean("IP_SOURCE_ROUTING_ENABLED", None if value is None else value > 0, source, raw,
                        "Kernel accepts source-routed packets", "network_security",
                        "the kernel parameter could not be read")

    def icmp_redirects_enabled(self) -> ControlEvidence:
        value, source, raw = self.system.sysctl("net.ipv4.conf.all.accept_redirects")
        return _boolean("ICMP_REDIRECTS_ENABLED", None if value is None else value > 0, source, raw,
                        "Kernel accepts ICMP redirect messages", "network_security",
                        "the kernel parameter could not be read")

    def unused_interfaces_disabled(self) -> ControlEvidence:
        links = self.system.run("ip -o link show 2>/dev/null")
        addresses = self.system.run("ip -o addr show 2>/dev/null")
        if not links.ok or not links.text:
            return unknown("UNUSED_INTERFACES_DISABLED", "the interface list could not be read",
                           "ip -o link show", security_meaning="Interfaces not in use are administratively down",
                           category="network_security")

        addressed = set(re.findall(r"^\d+:\s+(\S+)\s+inet", addresses.stdout, re.MULTILINE))
        idle_but_up = []
        for index, name, flags in re.findall(r"^(\d+):\s+([^:@]+)[@:]\s*.*?<([^>]*)>", links.stdout, re.MULTILINE):
            name = name.strip()
            if name == "lo" or name in addressed:
                continue
            if "UP" in flags.split(","):
                idle_but_up.append(name)

        return ControlEvidence(
            "UNUSED_INTERFACES_DISABLED", not idle_but_up, "ip -o link show / ip -o addr show",
            "Interfaces not in use are administratively down", "network_security",
            links.text,
            note=None if not idle_but_up else f"up with no address: {', '.join(idle_but_up)}",
        )

    # ------------------------------------------------------------ logging

    def logging_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state(
            "rsyslog", "syslog-ng", "systemd-journald", "syslog"
        )
        return _boolean("LOGGING_ENABLED", active, source, raw,
                        "System logging daemon is running", "logging",
                        "systemd could not be queried for a logging daemon")

    def remote_syslog_enabled(self) -> ControlEvidence:
        rsyslog = self.system.read(RSYSLOG_PATHS)
        if rsyslog.text:
            forwarding = re.search(
                r"^\s*[^#\n]*(@@?[\w.\-\[\]:]+|action\s*\([^)]*omfwd|target\s*=)",
                rsyslog.stdout, re.MULTILINE | re.IGNORECASE,
            )
            if forwarding:
                return ControlEvidence(
                    "REMOTE_SYSLOG_ENABLED", True, RSYSLOG_PATHS,
                    "Logs are forwarded to a central collector", "logging", forwarding.group(0).strip(),
                )

        syslog_ng = self.system.read(SYSLOG_NG_PATHS)
        if re.search(r"destination[^;]*\b(network|tcp|udp|syslog)\s*\(", syslog_ng.stdout, re.IGNORECASE):
            return ControlEvidence(
                "REMOTE_SYSLOG_ENABLED", True, SYSLOG_NG_PATHS,
                "Logs are forwarded to a central collector", "logging", syslog_ng.text,
            )

        upload, upload_source, upload_raw = self.system.service_state("systemd-journal-upload")
        if upload:
            return ControlEvidence(
                "REMOTE_SYSLOG_ENABLED", True, upload_source,
                "Logs are forwarded to a central collector", "logging", upload_raw,
            )

        if not rsyslog.text and not syslog_ng.text and upload is None:
            return unknown("REMOTE_SYSLOG_ENABLED", "no syslog configuration was readable",
                           RSYSLOG_PATHS, security_meaning="Central log forwarding", category="logging")

        return ControlEvidence(
            "REMOTE_SYSLOG_ENABLED", False, RSYSLOG_PATHS,
            "Logs are forwarded to a central collector", "logging",
            rsyslog.text or syslog_ng.text,
            note="no forwarding target found in the syslog configuration",
        )

    def configuration_change_logging(self) -> ControlEvidence:
        active, source, raw = self.system.service_state("auditd")
        if active is None:
            return unknown("CONFIGURATION_CHANGE_LOGGING", "systemd could not be queried for auditd",
                           source, security_meaning="Configuration changes are audited", category="logging")
        if not active:
            return ControlEvidence(
                "CONFIGURATION_CHANGE_LOGGING", False, source,
                "Configuration changes are audited", "logging", raw,
                note="auditd is not running",
            )

        rules = self.system.run("auditctl -l 2>/dev/null")
        watching = bool(rules.text) and "no rules" not in rules.text.lower()
        return ControlEvidence(
            "CONFIGURATION_CHANGE_LOGGING", watching, "auditctl -l",
            "Configuration changes are audited", "logging", rules.text or raw,
            note=None if watching else "auditd is running but no audit rules are loaded",
        )

    def utm_logging_enabled(self) -> ControlEvidence:
        return unknown(
            "UTM_LOGGING_ENABLED",
            "a Linux host runs no unified threat management engine to log",
            security_meaning="UTM inspection logging", category="logging",
        )

    # ------------------------------------------------------------ time and updates

    def ntp_enabled(self) -> ControlEvidence:
        timedate = self.system.run("timedatectl show -p NTP --value 2>/dev/null")
        if timedate.ok and timedate.text:
            return ControlEvidence(
                "NTP_ENABLED", timedate.text.strip().lower() in {"yes", "true", "1"},
                "timedatectl show -p NTP", "Time is synchronised from a time source",
                "time_security", timedate.text,
            )

        active, source, raw = self.system.service_state("chronyd", "chrony", "ntp", "ntpd", "systemd-timesyncd")
        return _boolean("NTP_ENABLED", active, source, raw,
                        "Time is synchronised from a time source", "time_security",
                        "neither timedatectl nor systemd reported a time daemon")

    def ntp_authentication_enabled(self) -> ControlEvidence:
        conf = self.system.read(TIME_SYNC_PATHS)
        if not conf.text:
            return unknown("NTP_AUTHENTICATION_ENABLED", "no chrony or ntp configuration was readable",
                           TIME_SYNC_PATHS, security_meaning="Time sources are cryptographically authenticated",
                           category="time_security")

        authenticated = re.search(
            r"^\s*(keyfile|trustedkey|authselectmode|ntsdumpdir)\b|^\s*server\s+\S+.*\b(key\s+\d+|nts)\b",
            conf.stdout, re.MULTILINE | re.IGNORECASE,
        )
        return ControlEvidence(
            "NTP_AUTHENTICATION_ENABLED", bool(authenticated), TIME_SYNC_PATHS,
            "Time sources are cryptographically authenticated", "time_security",
            authenticated.group(0).strip() if authenticated else conf.text,
            note=None if authenticated else "no key, trustedkey or NTS option is configured for any time source",
        )

    def firmware_auto_update_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state(
            "unattended-upgrades", "dnf-automatic.timer", "yum-cron", "apt-daily-upgrade.timer"
        )
        if active:
            return ControlEvidence(
                "FIRMWARE_AUTO_UPDATE_ENABLED", True, source,
                "Updates are installed automatically", "system_security", raw,
            )

        auto = self.system.read("/etc/apt/apt.conf.d/20auto-upgrades")
        if auto.text:
            enabled = bool(re.search(r'Unattended-Upgrade"\s*"1"', auto.stdout))
            return ControlEvidence(
                "FIRMWARE_AUTO_UPDATE_ENABLED", enabled, "/etc/apt/apt.conf.d/20auto-upgrades",
                "Updates are installed automatically", "system_security", auto.text,
            )

        if active is None:
            return unknown("FIRMWARE_AUTO_UPDATE_ENABLED",
                           "no update timer could be queried and no apt auto-upgrade file was readable",
                           source, security_meaning="Automatic update installation",
                           category="system_security")

        return ControlEvidence(
            "FIRMWARE_AUTO_UPDATE_ENABLED", False, source,
            "Updates are installed automatically", "system_security", raw,
            note="no automatic update service or timer is active",
        )

    # ------------------------------------------------------------ monitoring

    def snmp_enabled(self) -> ControlEvidence:
        active, source, raw = self.system.service_state("snmpd")
        if active:
            return _boolean("SNMP_ENABLED", True, source, raw,
                            "SNMP agent exposed for monitoring", "monitoring")

        listening, port_source, port_raw = self.system.port_open(161)
        if listening is None:
            return _boolean("SNMP_ENABLED", active, source, raw,
                            "SNMP agent exposed for monitoring", "monitoring",
                            "neither systemd nor a socket listing could be read")
        return _boolean("SNMP_ENABLED", bool(active) or listening, port_source, port_raw,
                        "SNMP agent exposed for monitoring", "monitoring")


# Canonical control -> probe method. Every control in the universal security model that a
# Linux host can speak to appears here; the rest are answered unknown by their probe.
LINUX_PROBES: Dict[str, str] = {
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


class LinuxCollector(BaseCollector):
    """Collects real security evidence from a Linux host."""

    os_family = OS_FAMILY

    def collect(self, device: Any) -> RawConfiguration:
        from app.services.collectors.os_collector import collect_os_evidence

        return collect_os_evidence(
            device=device,
            os_family=OS_FAMILY,
            probe_class=LinuxProbes,
            probe_map=LINUX_PROBES,
            system_class=_LinuxSystem,
        )
