"""Shared driver for the operating-system collectors.

Both OS collectors do the same three things - open a transport, run every probe their OS
knows, and make sure each control the device's policy requires is represented - so that
sequence lives here and ``linux.py`` / ``windows.py`` stay probe tables.
"""

import logging
from typing import Any, Dict, List, Type

from app.services.collectors.base import RawConfiguration
from app.services.collectors.os_evidence import (
    ControlEvidence,
    build_document,
    document_as_text,
    resolve_canonical,
    unknown,
)
from app.services.collectors.os_runner import build_runner

logger = logging.getLogger(__name__)


def _required_controls(device: Any) -> Dict[str, str]:
    """``resolved canonical name -> the key the device policy uses``."""
    if isinstance(device, dict):
        required = device.get("required_configuration") or {}
    else:
        required = getattr(device, "required_configuration", None) or {}
    if not isinstance(required, dict):
        return {}
    return {resolve_canonical(key): key for key in required}


def collect_os_evidence(
    device: Any,
    os_family: str,
    probe_class: Type,
    probe_map: Dict[str, str],
    system_class: Type,
) -> RawConfiguration:
    """Run every probe against one live host and return the evidence document.

    A probe that raises is recorded as unknown rather than aborting the collection: one
    unreadable control must not cost the audit the other twenty-nine.
    """
    device_id = device["device_id"] if isinstance(device, dict) else getattr(device, "device_id", str(device))
    hostname = device.get("hostname") if isinstance(device, dict) else getattr(device, "hostname", None)

    runner = build_runner(device, os_family)
    logger.info(
        "Collecting %s security evidence for '%s' over %s (%s)",
        os_family, device_id, runner.transport, runner.target,
    )

    try:
        identity = runner.identify()
        if identity.error:
            raise RuntimeError(
                f"Could not run commands on {runner.target} over {runner.transport}: {identity.error}"
            )

        probes = probe_class(system_class(runner))
        evidence: List[ControlEvidence] = []
        for canonical_name, method_name in probe_map.items():
            try:
                evidence.append(getattr(probes, method_name)())
            except Exception as err:
                logger.warning("Probe for '%s' failed on %s: %s", canonical_name, device_id, err)
                evidence.append(
                    unknown(canonical_name, f"the probe failed on this host ({type(err).__name__}: {err})")
                )

        collected = {resolve_canonical(item.canonical_name) for item in evidence}
        for resolved, policy_key in _required_controls(device).items():
            if resolved not in collected:
                evidence.append(
                    unknown(
                        policy_key,
                        f"no {os_family} probe exists for this control, so it cannot be "
                        f"determined from the host",
                    )
                )

        document = build_document(
            device_id=device_id,
            os_family=os_family,
            evidence=evidence,
            transport=runner.transport,
            target=runner.target,
            hostname=hostname,
            identity=identity.text[:200] or None,
        )
    except Exception as err:
        import sys
        fail_text = f"[PRAMAAN-SYSTEM] COLLECTION FAILED\n[PRAMAAN-SYSTEM] Error: {err}"
        logger.error(fail_text)
        sys.stdout.write(fail_text + "\n")
        sys.stdout.flush()
        raise err
    finally:
        runner.close()

    determined = document["controls_determined"]
    logger.info(
        "Collected %s/%s controls from %s host '%s' (%s unknown)",
        determined, document["controls_total"], os_family, device_id, document["controls_unknown"],
    )

    import json
    import platform
    import sys

    sys_log_lines = []
    sys_log_lines.append("[PRAMAAN-SYSTEM] ===== APPLICATION HOST COLLECTION =====")
    sys_log_lines.append(f"[PRAMAAN-SYSTEM] Hostname: {platform.node()}")
    sys_log_lines.append(f"[PRAMAAN-SYSTEM] OS: {platform.system()}")
    sys_log_lines.append(f"[PRAMAAN-SYSTEM] OS Version: {platform.platform()}")
    sys_log_lines.append("[PRAMAAN-SYSTEM] Collection successful: true")
    sys_log_lines.append("[PRAMAAN-SYSTEM] Raw collected system configuration:")
    sys_log_lines.append(json.dumps(document, indent=2, default=str))
    sys_log_lines.append("[PRAMAAN-SYSTEM] Extracted system fields:")
    for ctrl in document.get("controls", []):
        sys_log_lines.append(
            f"[PRAMAAN-SYSTEM]   canonical_name: '{ctrl.get('canonical_name')}' | "
            f"value: {json.dumps(ctrl.get('value'))} | "
            f"source_field: '{ctrl.get('source_field')}'"
        )
    sys_log_lines.append("[PRAMAAN-SYSTEM] ===== END SYSTEM COLLECTION =====")

    full_sys_log = "\n".join(sys_log_lines)
    logger.info(full_sys_log)
    sys.stdout.write(full_sys_log + "\n")
    sys.stdout.flush()

    return RawConfiguration(
        device_id=device_id,
        vendor=(device.get("vendor") if isinstance(device, dict) else getattr(device, "vendor", "")) or os_family,
        raw_text=document_as_text(document),
        metadata={
            "hostname": document.get("hostname") or device_id,
            "os_family": os_family,
            "collection_method": runner.transport,
            "target": runner.target,
            "identity": document.get("identity"),
            "evidence_schema": document["pramaan_evidence"],
            "controls_total": document["controls_total"],
            "controls_determined": determined,
            "controls_unknown": document["controls_unknown"],
            "status": "SUCCESS",
        },
    )
