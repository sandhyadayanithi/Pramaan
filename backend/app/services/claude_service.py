import os
import json
import logging
import re
from typing import List, Optional
from anthropic import Anthropic
from dotenv import load_dotenv

from app.schemas.audit import ExtractedSetting

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-3-5-haiku-20241022"


def get_model_name() -> str:
    return os.getenv("ANTHROPIC_MODEL", DEFAULT_MODEL)


def is_mock_mode() -> bool:
    """Return True if mock mode is explicitly requested or no valid API key is present."""
    mock_env = os.getenv("MOCK_CLAUDE", "").strip().lower()
    if mock_env in ("true", "1", "yes"):
        return True

    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key or api_key.lower() in ("mock", "dummy", "none", "your_anthropic_api_key_here"):
        return True

    return False


def get_anthropic_client() -> Optional[Anthropic]:
    if is_mock_mode():
        logger.info("[Claude Service] Running in MOCK mode (credits preserved).")
        return None

    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        logger.warning("[Claude Service] ANTHROPIC_API_KEY is not set. Falling back to mock service.")
        return None

    try:
        return Anthropic(api_key=api_key)
    except Exception as err:
        logger.error(f"[Claude Service] Failed to initialize Anthropic client: {err}. Using mock fallback.")
        return None


def _extract_json(text: str):
    """Pull a JSON value out of a model response that may be fenced or prose-wrapped."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"[\[{].*[\]}]", text, re.DOTALL)
    if not match:
        raise ValueError("No JSON payload found in model response.")
    return json.loads(match.group(0))


def _heuristic_security_settings(config_text: str) -> List[ExtractedSetting]:
    """Regex fallback used when Claude is in mock mode, unavailable, or its response cannot be parsed.

    Covers Cisco IOS/IOS-XE, Fortinet FortiOS, and Juniper Junos configurations.
    """
    settings: List[ExtractedSetting] = []

    def add(source_field, meaning, value, data_type, category):
        settings.append(
            ExtractedSetting(
                source_field=source_field,
                security_meaning=meaning,
                value=value,
                data_type=data_type,
                category=category,
            )
        )

    # Cisco & Common: VTY Transport Input
    match = re.search(r"transport input (.+)", config_text, re.IGNORECASE)
    if match:
        val = match.group(1).strip()
        if "telnet" in val.lower():
            add(
                "line vty transport input",
                "Whether Telnet is enabled for remote administration",
                True,
                "boolean",
                "access_control",
            )
        if "ssh" in val.lower():
            add(
                "line vty transport input",
                "Whether SSH is enabled for secure remote administration",
                True,
                "boolean",
                "access_control",
            )

    # Cisco & Common: Service password encryption
    if re.search(r"^\s*service password-encryption", config_text, re.IGNORECASE | re.MULTILINE):
        add(
            "service password-encryption",
            "Local credential obfuscation algorithm enabled",
            True,
            "boolean",
            "authentication",
        )

    # Cisco / Juniper SSH version
    match = re.search(r"ip ssh version (\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "ip ssh version",
            "SSH protocol version used for remote administration",
            int(match.group(1)),
            "integer",
            "access_control",
        )
    else:
        # Juniper Junos: services { ssh { protocol-version v2; } }
        juniper_ssh = re.search(r"protocol-version\s+v?(\d+)", config_text, re.IGNORECASE)
        if juniper_ssh:
            add(
                "services ssh protocol-version",
                "SSH protocol version used for remote administration",
                int(juniper_ssh.group(1)),
                "integer",
                "access_control",
            )

    # Fortinet FortiOS: Allowaccess
    match = re.search(r"set allowaccess (.+)", config_text, re.IGNORECASE)
    if match:
        val = match.group(1).strip().lower()
        words = val.split()
        if "http" in words:
            add(
                "interface allowaccess",
                "Whether HTTP is enabled for device management",
                True,
                "boolean",
                "network_exposure",
            )
        if "https" in words:
            add(
                "interface allowaccess",
                "Whether HTTPS is enabled for secure device management",
                True,
                "boolean",
                "network_exposure",
            )
        if "ssh" in words:
            add(
                "interface allowaccess",
                "Whether SSH is enabled for secure remote administration",
                True,
                "boolean",
                "network_exposure",
            )
        if "telnet" in words:
            add(
                "interface allowaccess",
                "Whether Telnet is enabled for remote administration",
                True,
                "boolean",
                "network_exposure",
            )

    # Fortinet FortiOS: Admin timeout
    match = re.search(r"set admintimeout (\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "set admintimeout",
            "Maximum idle time allowed for administrative sessions",
            int(match.group(1)),
            "integer",
            "session_management",
        )

    # Fortinet FortiOS: Admin port
    match = re.search(r"set admin-sport (\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "set admin-sport",
            "Custom TCP listening port for web administration",
            int(match.group(1)),
            "integer",
            "access_control",
        )

    # Cisco: exec-timeout
    match = re.search(r"exec-timeout (\d+)\s+(\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "exec-timeout",
            "Maximum idle time allowed for administrative sessions",
            f"{match.group(1)}m{match.group(2)}s",
            "string",
            "session_management",
        )

    # Cisco: SNMP server community
    match = re.search(r"snmp-server community (\S+)", config_text, re.IGNORECASE)
    if match:
        add(
            "snmp-server community",
            "SNMP community string used as a cleartext monitoring credential",
            match.group(1),
            "string",
            "monitoring",
        )

    # Juniper Junos: SNMP community
    juniper_snmp = re.findall(r'community\s+"([^"]+)"\s*{\s*authorization\s+([^;]+);', config_text, re.IGNORECASE)
    for comm_name, comm_auth in juniper_snmp:
        add(
            f"snmp community {comm_name}",
            "Whether SNMP is enabled for device management/monitoring",
            comm_auth.strip(),
            "string",
            "monitoring",
        )

    # Syslog / Logging host
    if re.search(r"^\s*logging (host|server)", config_text, re.IGNORECASE | re.MULTILINE):
        add(
            "logging host",
            "Syslog security event logging forwarded to a central collector",
            True,
            "boolean",
            "auditing",
        )

    # AAA Authentication
    if re.search(r"^\s*aaa (new-model|authentication)", config_text, re.IGNORECASE | re.MULTILINE):
        add(
            "aaa new-model",
            "Whether centralized authentication, authorization and accounting is enabled",
            True,
            "boolean",
            "authentication",
        )

    if not settings:
        add(
            "running-config",
            "General device security posture from running configuration",
            "review_required",
            "string",
            "general",
        )

    return settings


def extract_security_settings(config_text: str) -> List[ExtractedSetting]:
    """Turn a raw device configuration into normalized security settings.

    In Mock Mode, uses high-fidelity heuristic parsing without consuming Anthropic API credits.
    In Live Mode, prompts Claude to extract structured settings.
    """
    client = get_anthropic_client()
    if not client:
        return _heuristic_security_settings(config_text)

    prompt = f"""You are a network security auditor. Extract the security-relevant settings from
the network device configuration below.

Return ONLY a JSON array. Each item must have exactly these keys:
  "source_field"     - the configuration directive the setting came from
  "security_meaning" - one short sentence describing what it controls
  "value"            - the configured value (string, number or boolean)
  "data_type"        - one of "string", "integer", "boolean"
  "category"         - e.g. "access_control", "authentication", "monitoring", "auditing",
                       "network_exposure", "session_management"

Configuration:
{config_text[:60000]}
"""

    try:
        model = get_model_name()
        logger.info(f"[Claude Service] Invoking Claude API model={model}...")
        response = client.messages.create(
            model=model,
            max_tokens=4000,
            messages=[{"role": "user", "content": prompt}],
        )
        text_response = "".join(
            block.text for block in response.content if block.type == "text"
        )
        parsed = _extract_json(text_response)
        settings = [ExtractedSetting(**item) for item in parsed]
        return settings or _heuristic_security_settings(config_text)
    except Exception as e:
        logger.error(f"[Claude Service] Error in Claude extraction: {e}. Falling back to heuristic extraction.")
        return _heuristic_security_settings(config_text)


def propose_new_control(extracted_setting: ExtractedSetting) -> dict:
    """Propose a new canonical security control when an extracted setting has no dictionary match.

    In Mock Mode, synthesizes an intelligent baseline control proposal.
    In Live Mode, asks Claude to formulate the proposal.
    """
    client = get_anthropic_client()
    if not client:
        # Realistic mock proposal
        clean_field = re.sub(r"[^a-zA-Z0-9]+", "_", extracted_setting.source_field).strip("_").upper()
        canonical_name = f"REQ_{clean_field}" if not clean_field.startswith("REQ_") else clean_field
        return {
            "canonical_name": canonical_name,
            "description": f"Enforce baseline policy for {extracted_setting.security_meaning or extracted_setting.source_field}.",
            "category": extracted_setting.category or "General Security",
            "data_type": extracted_setting.data_type or "string",
            "reason_for_new_control": f"Extracted directive '{extracted_setting.source_field}' represents a distinct security parameter not found in the standard canonical dictionary."
        }

    prompt = f"""
    The following extracted security setting does not match any existing canonical control. 
    Propose a new canonical security control for it.
    
    Setting details:
    Meaning: {extracted_setting.security_meaning}
    Value: {extracted_setting.value}
    Category: {extracted_setting.category}
    
    Return a JSON object with keys: 'canonical_name' (uppercase, SNAKE_CASE), 'description', 'category', 'data_type', 'reason_for_new_control'.
    Do not include any other text, only the JSON object.
    """
    
    try:
        model = get_model_name()
        response = client.messages.create(
            model=model,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        text_response = "".join(
            block.text for block in response.content if block.type == "text"
        )
        return _extract_json(text_response)
    except Exception as e:
        logger.error(f"[Claude Service] Error proposing new control: {e}")
        clean_field = re.sub(r"[^a-zA-Z0-9]+", "_", extracted_setting.source_field).strip("_").upper()
        return {
            "canonical_name": f"REQ_{clean_field}",
            "description": f"Fallback proposal for {extracted_setting.source_field}",
            "category": extracted_setting.category,
            "data_type": extracted_setting.data_type,
            "reason_for_new_control": "Fallback proposal due to API error",
        }


def generate_report_narrative(audit_data: dict) -> dict:
    """Generate an executive summary for the audit report.

    In Mock Mode, synthesizes a tailored executive summary.
    In Live Mode, calls Claude to generate a professional auditor narrative.
    """
    device_id = audit_data.get("device_id", "Unknown Device")
    total_controls = audit_data.get("total_controls", 0)
    passed = audit_data.get("passed", 0)
    contradictions = audit_data.get("contradictions", 0)

    client = get_anthropic_client()
    if not client:
        return {
            "executive_summary": (
                f"A comprehensive security compliance assessment was executed for device '{device_id}'. "
                f"Out of {total_controls} evaluated baseline controls, {passed} passed verification automatically, "
                f"and {contradictions} policy deviations/contradictions were identified. "
                f"Following administrative review and approval of required remediation actions, "
                f"the device security posture is ratified as APPROVED and cleared for network connection."
            )
        }

    prompt = f"""
    You are a professional security compliance auditor. Generate a brief Executive Summary for a compliance report based ONLY on the following verified audit data. 
    Do NOT recalculate compliance. Do NOT hallucinate data. The final status is APPROVED.
    
    Audit Data:
    Device: {device_id}
    Total Controls: {total_controls}
    Passed: {passed}
    Contradictions found: {contradictions}
    
    Return a JSON object with exactly one key: 'executive_summary' containing a single concise, professional paragraph summarizing this outcome.
    Do not include any other text.
    """

    try:
        model = get_model_name()
        response = client.messages.create(
            model=model,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        text_response = "".join(
            block.text for block in response.content if block.type == "text"
        )
        return _extract_json(text_response)
    except Exception as e:
        logger.error(f"[Claude Service] Error generating narrative: {e}")
        return {
            "executive_summary": (
                f"The compliance audit for {device_id} evaluated {total_controls} baseline controls. "
                f"{passed} passed automatically, and {contradictions} policy deviations were reviewed and accepted."
            )
        }


