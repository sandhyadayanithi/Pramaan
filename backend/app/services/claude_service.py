import os
import json
import re
from typing import List
from anthropic import Anthropic
from app.schemas.audit import ExtractedSetting

CLAUDE_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5")


def get_anthropic_client():
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("WARNING: ANTHROPIC_API_KEY is not set. Using dummy Claude service.")
        return None
    return Anthropic(api_key=api_key)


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
    """Regex fallback used when Claude is unavailable or its response cannot be parsed.

    Covers the directives that matter across the Cisco IOS, Cisco ASA and FortiOS
    configurations the external lab devices return.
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

    match = re.search(r"transport input (.+)", config_text, re.IGNORECASE)
    if match:
        add(
            "line vty transport input",
            "Permitted management protocols on virtual terminal lines",
            match.group(1).strip(),
            "string",
            "access_control",
        )

    if re.search(r"^\s*service password-encryption", config_text, re.IGNORECASE | re.MULTILINE):
        add(
            "service password-encryption",
            "Password obfuscation for locally stored credentials",
            True,
            "boolean",
            "authentication",
        )

    match = re.search(r"ip ssh version (\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "ip ssh version",
            "SSH protocol version enforced for encrypted administration",
            int(match.group(1)),
            "integer",
            "access_control",
        )

    match = re.search(r"set allowaccess (.+)", config_text, re.IGNORECASE)
    if match:
        add(
            "interface allowaccess",
            "Administrative services exposed on an interface",
            match.group(1).strip(),
            "string",
            "network_exposure",
        )

    match = re.search(r"set admintimeout (\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "set admintimeout",
            "Idle timeout before an administrative session is closed",
            int(match.group(1)),
            "integer",
            "session_management",
        )

    match = re.search(r"exec-timeout (\d+)\s+(\d+)", config_text, re.IGNORECASE)
    if match:
        add(
            "exec-timeout",
            "Idle timeout before an administrative session is closed",
            f"{match.group(1)}m{match.group(2)}s",
            "string",
            "session_management",
        )

    match = re.search(r"snmp-server community (\S+)", config_text, re.IGNORECASE)
    if match:
        add(
            "snmp-server community",
            "SNMP community string used as a cleartext monitoring credential",
            match.group(1),
            "string",
            "monitoring",
        )

    if re.search(r"^\s*logging (host|server)", config_text, re.IGNORECASE | re.MULTILINE):
        add(
            "logging host",
            "Syslog security event logging forwarded to a collector",
            True,
            "boolean",
            "auditing",
        )

    if re.search(r"^\s*aaa new-model", config_text, re.IGNORECASE | re.MULTILINE):
        add(
            "aaa new-model",
            "Centralised authentication, authorization and accounting enabled",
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

    The same function serves both workflows: the mock configuration produced by a vendor
    collector for a standard device, and the live ``show running-config`` /
    ``show full-configuration`` output pulled off an external lab device with netmiko.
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
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=8000,
            messages=[{"role": "user", "content": prompt}],
        )
        text_response = "".join(
            block.text for block in response.content if block.type == "text"
        )
        parsed = _extract_json(text_response)
        settings = [ExtractedSetting(**item) for item in parsed]
        return settings or _heuristic_security_settings(config_text)
    except Exception as e:
        print(f"Error extracting security settings: {e}")
        return _heuristic_security_settings(config_text)


def propose_new_control(extracted_setting: ExtractedSetting) -> dict:
    client = get_anthropic_client()
    if not client:
        return {
            "canonical_name": "PROPOSED_DUMMY_CONTROL",
            "description": "Dummy description for testing",
            "category": extracted_setting.category,
            "data_type": extracted_setting.data_type,
            "reason_for_new_control": "No API key provided"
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
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}]
        )
        text_response = "".join(
            block.text for block in response.content if block.type == "text"
        )
        return _extract_json(text_response)
    except Exception as e:
        print(f"Error proposing new control: {e}")
        return {
            "canonical_name": "PROPOSED_NEW_CONTROL",
            "description": "Failed to generate proposal",
            "category": extracted_setting.category,
            "data_type": extracted_setting.data_type,
            "reason_for_new_control": "Fallback proposal due to error"
        }

def generate_report_narrative(audit_data: dict) -> dict:
    client = get_anthropic_client()
    if not client:
        return {
            "executive_summary": "This is a dummy executive summary. The device was audited and found to have several contradictions, which were all reviewed and approved by the administrator. The device is now considered compliant and ready for connection."
        }
        
    prompt = f"""
    You are a professional security compliance auditor. Generate a brief Executive Summary for a compliance report based ONLY on the following verified audit data. 
    Do NOT recalculate compliance. Do NOT hallucinate data. The final status is APPROVED.
    
    Audit Data:
    Device: {audit_data.get('device_id')}
    Total Controls: {audit_data.get('total_controls')}
    Passed: {audit_data.get('passed')}
    Contradictions found: {audit_data.get('contradictions')}
    
    Return a JSON object with exactly one key: 'executive_summary' containing a single concise, professional paragraph summarizing this outcome.
    Do not include any other text.
    """
    
    try:
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}]
        )
        text_response = "".join(
            block.text for block in response.content if block.type == "text"
        )
        return _extract_json(text_response)
    except Exception as e:
        print(f"Error generating narrative: {e}")
        return {
            "executive_summary": f"The compliance audit for {audit_data.get('device_id')} evaluated {audit_data.get('total_controls')} controls. {audit_data.get('passed')} passed automatically, and {audit_data.get('contradictions')} contradictions were reviewed and manually accepted."
        }

