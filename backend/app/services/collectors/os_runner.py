"""Command transports used by the operating-system collectors.

The Linux and Windows collectors do not read a device "running configuration": there is
no such thing on a general-purpose OS. They interrogate the live system - config files,
service managers, kernel parameters, the registry - one command at a time. This module
is the only place that knows *how* a command is executed, so the probe tables in
``linux.py`` and ``windows.py`` stay pure OS knowledge.

Three transports are supported:

* ``LocalShellRunner`` / ``LocalPowerShellRunner`` - audit the machine this backend runs
  on, used when the device record carries no address.
* ``SSHShellRunner`` / ``SSHPowerShellRunner`` - audit a remote host over SSH (paramiko).
  Windows commands are sent as a base64 ``-EncodedCommand`` so no quoting is involved.
* ``WinRMRunner`` - audit a remote Windows host over WinRM/PowerShell remoting, used
  when the operator points at 5985/5986 (requires ``pywinrm``).

Every runner returns a :class:`CommandResult` and never raises for a failing command: a
probe that cannot be answered must degrade to "unknown", never to a fabricated value.
"""

import base64
import logging
import platform
import shutil
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# Per-command wall-clock limit. Every probe command is a cheap local read; anything that
# blocks longer than this is treated as undeterminable rather than allowed to hang the
# collection request.
COMMAND_TIMEOUT_SECONDS = 15
CONNECT_TIMEOUT_SECONDS = 10

WINRM_PORTS = (5985, 5986)


@dataclass
class CommandResult:
    """The outcome of one command, successful or not."""

    command: str
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        """True when the command ran and reported success."""
        return self.error is None and self.exit_code == 0

    @property
    def text(self) -> str:
        return (self.stdout or "").strip()

    @property
    def combined(self) -> str:
        """stdout plus stderr - some tools (``ssh -V``) report on stderr."""
        return "\n".join(part for part in ((self.stdout or "").strip(), (self.stderr or "").strip()) if part)


class CommandRunner(ABC):
    """Executes single commands against one target system."""

    transport: str = "unknown"
    os_family: str = "unknown"

    def __init__(self, target: str):
        self.target = target

    @abstractmethod
    def run(self, command: str) -> CommandResult:
        """Run one command and return its result. Must not raise."""

    @property
    @abstractmethod
    def identity_command(self) -> str:
        """A cheap command that proves the target answers and names the OS."""

    def identify(self) -> CommandResult:
        return self.run(self.identity_command)

    def close(self) -> None:
        """Release any connection held by this runner."""


# --------------------------------------------------------------------------- local


class _LocalRunner(CommandRunner):
    """Shared subprocess plumbing for the two local runners."""

    def __init__(self):
        super().__init__(target=platform.node() or "localhost")

    def _exec(self, argv: list) -> CommandResult:
        command = " ".join(argv[-1:]) or argv[0]
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=COMMAND_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CommandResult(command=command, error=f"timed out after {COMMAND_TIMEOUT_SECONDS}s")
        except Exception as err:  # missing interpreter, permission denied, ...
            return CommandResult(command=command, error=f"{type(err).__name__}: {err}")

        return CommandResult(
            command=command,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            exit_code=completed.returncode,
        )


class LocalShellRunner(_LocalRunner):
    """Runs POSIX shell commands on the machine hosting this backend."""

    transport = "LOCAL_SHELL"
    os_family = "linux"

    @property
    def identity_command(self) -> str:
        return "uname -a"

    def run(self, command: str) -> CommandResult:
        return self._exec(["/bin/sh", "-c", command])


class LocalPowerShellRunner(_LocalRunner):
    """Runs PowerShell on the Windows machine hosting this backend."""

    transport = "LOCAL_POWERSHELL"
    os_family = "windows"

    @property
    def identity_command(self) -> str:
        return "[System.Environment]::OSVersion.VersionString"

    def run(self, command: str) -> CommandResult:
        executable = shutil.which("powershell") or shutil.which("pwsh")
        if not executable:
            return CommandResult(command=command, error="no PowerShell interpreter on PATH")
        return self._exec([executable, "-NoProfile", "-NonInteractive", "-Command", command])


# --------------------------------------------------------------------------- ssh


def _ssh_client(host: str, port: int, username: str, password: Optional[str]):
    try:
        import paramiko
    except ImportError as err:  # pragma: no cover - dependency guard
        raise RuntimeError(
            "paramiko is required to audit a remote operating system over SSH. "
            "Install it with: pip install paramiko"
        ) from err

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        hostname=host,
        port=port,
        username=username,
        password=password or None,
        timeout=CONNECT_TIMEOUT_SECONDS,
        banner_timeout=CONNECT_TIMEOUT_SECONDS,
        auth_timeout=CONNECT_TIMEOUT_SECONDS,
        look_for_keys=True,
        allow_agent=True,
    )
    return client


class _SSHRunner(CommandRunner):
    """Shared SSH plumbing: one connection reused by every probe command."""

    def __init__(self, host: str, port: int, username: str, password: Optional[str]):
        super().__init__(target=f"{host}:{port}")
        self._client = _ssh_client(host, port, username, password)

    def _exec(self, command: str) -> CommandResult:
        try:
            _stdin, stdout, stderr = self._client.exec_command(command, timeout=COMMAND_TIMEOUT_SECONDS)
            out = stdout.read().decode("utf-8", "replace")
            err = stderr.read().decode("utf-8", "replace")
            code = stdout.channel.recv_exit_status()
        except Exception as err:
            return CommandResult(command=command, error=f"{type(err).__name__}: {err}")
        return CommandResult(command=command, stdout=out, stderr=err, exit_code=code)

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass


class SSHShellRunner(_SSHRunner):
    """Runs POSIX shell commands on a remote Linux/Unix host."""

    transport = "SSH_SHELL"
    os_family = "linux"

    @property
    def identity_command(self) -> str:
        return "uname -a"

    def run(self, command: str) -> CommandResult:
        return self._exec(command)


def encode_powershell(script: str) -> str:
    """Wrap a PowerShell script as ``-EncodedCommand`` so no shell quoting is involved."""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return f"powershell -NoProfile -NonInteractive -EncodedCommand {encoded}"


class SSHPowerShellRunner(_SSHRunner):
    """Runs PowerShell on a remote Windows host reached through OpenSSH for Windows."""

    transport = "SSH_POWERSHELL"
    os_family = "windows"

    @property
    def identity_command(self) -> str:
        return "[System.Environment]::OSVersion.VersionString"

    def run(self, command: str) -> CommandResult:
        result = self._exec(encode_powershell(command))
        # Report the PowerShell the probe asked for, not the base64 wrapper.
        result.command = command
        return result


# --------------------------------------------------------------------------- winrm


class WinRMRunner(CommandRunner):
    """Runs PowerShell on a remote Windows host over WinRM (PowerShell remoting)."""

    transport = "WINRM_POWERSHELL"
    os_family = "windows"

    def __init__(self, host: str, port: int, username: str, password: Optional[str]):
        super().__init__(target=f"{host}:{port}")
        try:
            import winrm
        except ImportError as err:  # pragma: no cover - dependency guard
            raise RuntimeError(
                "pywinrm is required to audit a remote Windows host over WinRM. "
                "Install it with: pip install pywinrm - or point the device at the "
                "OpenSSH port (22) instead."
            ) from err

        scheme = "https" if int(port) == 5986 else "http"
        self._session = winrm.Session(
            f"{scheme}://{host}:{port}/wsman",
            auth=(username, password or ""),
            transport="ntlm",
            server_cert_validation="ignore",
        )

    @property
    def identity_command(self) -> str:
        return "[System.Environment]::OSVersion.VersionString"

    def run(self, command: str) -> CommandResult:
        try:
            response = self._session.run_ps(command)
        except Exception as err:
            return CommandResult(command=command, error=f"{type(err).__name__}: {err}")
        return CommandResult(
            command=command,
            stdout=(response.std_out or b"").decode("utf-8", "replace"),
            stderr=(response.std_err or b"").decode("utf-8", "replace"),
            exit_code=response.status_code,
        )


# --------------------------------------------------------------------------- selection


def connection_details(device: Any) -> Dict[str, Any]:
    """Read connection details off a device record, if it carries any.

    External devices (Redis-backed) travel with a ``connection_config``; the PostgreSQL
    ``Device`` model has no address at all, which is what makes the local transport the
    fallback rather than an error.
    """
    if isinstance(device, dict):
        connection = device.get("connection_config") or {}
    else:
        connection = getattr(device, "connection_config", None) or {}

    if not isinstance(connection, dict):
        return {}

    host = str(connection.get("host") or "").strip()
    if not host:
        return {}

    return {
        "host": host,
        "port": int(connection.get("port") or 22),
        "username": str(connection.get("username") or ""),
        "password": connection.get("password") or "",
    }


def build_runner(device: Any, os_family: str) -> CommandRunner:
    """Pick the transport for ``device``: remote when it has an address, else local.

    Raises:
        RuntimeError: when there is no address and this backend is not running the OS
            that was asked for. Failing loudly is required - the alternative would be
            reporting another machine's posture as this device's evidence.
    """
    connection = connection_details(device)

    if connection:
        if os_family == "windows":
            if connection["port"] in WINRM_PORTS:
                return WinRMRunner(**connection)
            return SSHPowerShellRunner(**connection)
        return SSHShellRunner(**connection)

    running_on = platform.system().lower()
    if os_family == "linux" and running_on == "linux":
        return LocalShellRunner()
    if os_family == "windows" and running_on == "windows":
        return LocalPowerShellRunner()

    raise RuntimeError(
        f"No connection details for this {os_family} device, and this backend runs on "
        f"'{platform.system()}', so the {os_family} system cannot be reached. Register "
        f"the device as an external device with its host, port and credentials."
    )
