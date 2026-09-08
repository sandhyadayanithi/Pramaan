"""The bridge between OS collectors and Pramaan's universal security model.

An operating-system collector produces one :class:`ControlEvidence` per canonical
control: the value it actually observed, the command or file it came from, and the raw
output that proves it. ``None`` means "could not be determined" and is a first-class
outcome - a control that cannot be read is reported unknown, never guessed and never
filled in from the required configuration.

The evidence travels to the audit pipeline inside ``RawConfiguration.raw_text`` as a JSON
document (Redis stores raw text, so nothing in the session layer changes), and
:func:`normalize_os_evidence` turns it back into the ``NormalizedControl`` list the
existing compliance engine already consumes.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Bumped only if the document layout changes incompatibly.
EVIDENCE_SCHEMA = "pramaan.os_evidence.v1"

# Canonical names in ``security_controls`` are UPPER_SNAKE while a device's
# ``required_configuration`` keys are lower_snake and occasionally spell a control out in
# full. Both sides are folded through :func:`resolve_canonical` before being compared, so
# ``admin_idle_timeout_minutes`` and ``ADMIN_IDLE_TIMEOUT`` are understood as one control.
# Only synonyms are listed here - never an inverted control such as TELNET_DISABLED,
# which would silently flip the meaning of a value.
CANONICAL_ALIASES: Dict[str, str] = {
    "ADMIN_IDLE_TIMEOUT_MINUTES": "ADMIN_IDLE_TIMEOUT",
    "ADMIN_IDLE_TIMEOUT_MINS": "ADMIN_IDLE_TIMEOUT",
    "ADMIN_SESSION_TIMEOUT": "ADMIN_IDLE_TIMEOUT",
    "IDLE_TIMEOUT_MINUTES": "ADMIN_IDLE_TIMEOUT",
    "MIN_PASSWORD_LENGTH": "PASSWORD_MIN_LENGTH",
    "PASSWORD_MINIMUM_LENGTH": "PASSWORD_MIN_LENGTH",
    "PASSWORD_COMPLEXITY_ENABLED": "STRONG_PASSWORD_POLICY",
    "STRONG_PASSWORD_POLICY_ENABLED": "STRONG_PASSWORD_POLICY",
    "REMOTE_LOGGING_ENABLED": "REMOTE_SYSLOG_ENABLED",
    "SYSLOG_REMOTE_ENABLED": "REMOTE_SYSLOG_ENABLED",
    "PERMIT_ROOT_LOGIN": "ROOT_LOGIN_VIA_SSH",
    "ROOT_SSH_LOGIN": "ROOT_LOGIN_VIA_SSH",
    "ROOT_SSH_LOGIN_ENABLED": "ROOT_LOGIN_VIA_SSH",
    "AUTO_UPDATE_ENABLED": "FIRMWARE_AUTO_UPDATE_ENABLED",
    "PATCH_AUTO_UPDATE_ENABLED": "FIRMWARE_AUTO_UPDATE_ENABLED",
    "CONFIG_CHANGE_LOGGING": "CONFIGURATION_CHANGE_LOGGING",
}


def canonical_key(name: str) -> str:
    """Fold a control name to its comparison form: ``ssh version`` -> ``SSH_VERSION``."""
    return re.sub(r"[^A-Z0-9]+", "_", (name or "").strip().upper()).strip("_")


def resolve_canonical(name: str) -> str:
    """Comparison form of a control name with synonyms collapsed."""
    key = canonical_key(name)
    return CANONICAL_ALIASES.get(key, key)


@dataclass
class ControlEvidence:
    """One canonical control as actually observed on a live system.

    ``value is None`` means the control could not be determined on this system; ``note``
    then carries the reason so the auditor can see why it is unknown rather than false.
    """

    canonical_name: str
    value: Any = None
    source_field: Optional[str] = None
    security_meaning: str = ""
    category: str = "general"
    raw_output: Optional[str] = None
    note: Optional[str] = None

    @property
    def found(self) -> bool:
        return self.value is not None

    @property
    def data_type(self) -> str:
        if isinstance(self.value, bool):
            return "boolean"
        if isinstance(self.value, int):
            return "integer"
        if isinstance(self.value, float):
            return "float"
        if self.value is None:
            return "unknown"
        return "string"

    def as_dict(self) -> Dict[str, Any]:
        return {
            "canonical_name": self.canonical_name,
            "value": self.value,
            "found": self.found,
            "data_type": self.data_type,
            "source_field": self.source_field,
            "security_meaning": self.security_meaning,
            "category": self.category,
            # Trimmed: raw output is evidence, not a log dump.
            "raw_output": (self.raw_output or "")[:600] or None,
            "note": self.note,
        }


def unknown(canonical_name: str, reason: str, source_field: Optional[str] = None, **kwargs) -> ControlEvidence:
    """Evidence for a control this OS cannot answer. Value stays ``None``."""
    default_source = source_field or canonical_name.lower().replace("_", " ")
    return ControlEvidence(
        canonical_name=canonical_name,
        value=None,
        source_field=default_source,
        note=reason,
        **kwargs,
    )


def build_document(
    device_id: str,
    os_family: str,
    evidence: List[ControlEvidence],
    transport: str,
    target: str,
    hostname: Optional[str] = None,
    identity: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble the evidence document carried in ``RawConfiguration.raw_text``."""
    determined = [item for item in evidence if item.found]
    return {
        "pramaan_evidence": EVIDENCE_SCHEMA,
        "device_id": device_id,
        "os_family": os_family,
        "hostname": hostname,
        "identity": identity,
        "transport": transport,
        "target": target,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "controls_total": len(evidence),
        "controls_determined": len(determined),
        "controls_unknown": len(evidence) - len(determined),
        "controls": [item.as_dict() for item in evidence],
    }


def document_as_text(document: Dict[str, Any]) -> str:
    return json.dumps(document, indent=2, default=str)


def parse_document(raw_text: str) -> Optional[Dict[str, Any]]:
    """Return the evidence document in ``raw_text``, or ``None`` if it is not one.

    Vendor configurations are plain CLI text and fail this check immediately, which is
    what keeps the network-device path in the audit route untouched.
    """
    if not raw_text:
        return None
    stripped = raw_text.lstrip()
    if not stripped.startswith("{"):
        return None
    try:
        document = json.loads(stripped)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(document, dict) or document.get("pramaan_evidence") != EVIDENCE_SCHEMA:
        return None
    return document


def is_os_evidence(raw_text: str) -> bool:
    return parse_document(raw_text) is not None


def _control_id_lookup(db: Any) -> Dict[str, str]:
    """``resolved canonical name -> control_id`` from ``security_controls``.

    Best-effort: the universal model lives in PostgreSQL, but an unreachable database
    must only cost the finding its control id, never the actual value.
    """
    if db is None:
        return {}
    try:
        from app.models import SecurityControl

        return {
            resolve_canonical(row.canonical_name): row.control_id
            for row in db.query(SecurityControl).all()
        }
    except Exception as err:
        logger.warning("Could not read security_controls for OS evidence normalization: %s", err)
        return {}


def normalize_os_evidence(
    document: Dict[str, Any],
    required_config: Optional[Dict[str, Any]] = None,
    db: Any = None,
) -> List[Any]:
    """Turn an evidence document into ``NormalizedControl`` rows for the audit pipeline.

    Each control is emitted under the exact key the device's ``required_configuration``
    uses when the two names resolve to the same canonical control, so the existing
    compliance engine - which pairs required and actual by canonical name - matches
    without any change to its logic. Unknown values are emitted with ``found=False`` and
    become UNVERIFIED findings, exactly as a missing control does today.
    """
    from app.schemas.audit import NormalizedControl

    required_config = required_config or {}
    required_by_canonical = {resolve_canonical(key): key for key in required_config}
    control_ids = _control_id_lookup(db)

    normalized: List[NormalizedControl] = []
    for control in document.get("controls", []):
        collected_name = control.get("canonical_name")
        if not collected_name:
            continue

        resolved = resolve_canonical(collected_name)
        # Prefer the device policy's spelling so the compliance engine pairs them up.
        output_name = required_by_canonical.get(resolved, collected_name)
        value = control.get("value")
        found = value is not None

        source_field = control.get("source_field") or output_name.lower().replace("_", " ")
        note = control.get("note")
        meaning = control.get("security_meaning") or ""
        if note:
            meaning = f"{meaning} ({note})" if meaning else note

        normalized.append(
            NormalizedControl(
                control_id=control_ids.get(resolved),
                canonical_name=output_name,
                actual_value=value,
                required_value=required_config.get(output_name),
                source_field=source_field,
                source_value=str(value) if value is not None else None,
                security_meaning=meaning or None,
                # Evidence is read directly off the system: there is no fuzzy matching
                # step to be confident or unsure about.
                match_confidence=1.0 if found else 0.0,
                found=found,
                status="collected" if found else "unverified",
            )
        )

    return normalized
