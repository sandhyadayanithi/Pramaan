import json
from typing import Any, Dict
from app.schemas.audit import ExtractedSetting

def _flatten_dict(d: dict, parent_key: str = '', sep: str = '.') -> dict:
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(_flatten_dict(v, new_key, sep=sep).items())
        else:
            items.append((new_key, v))
    return dict(items)

def parse_configuration(actual_config: str) -> list[ExtractedSetting]:
    """
    Deterministically parses a raw configuration string into extracted settings.
    Expects a JSON string.
    """
    try:
        config_dict = json.loads(actual_config)
    except json.JSONDecodeError:
        print("Failed to decode configuration JSON.")
        return []

    flattened = _flatten_dict(config_dict)
    
    extracted = []
    for key, value in flattened.items():
        data_type = type(value).__name__
        extracted.append(
            ExtractedSetting(
                source_field=key,
                security_meaning=key.replace('.', ' ').replace('_', ' '),
                value=value,
                data_type=data_type,
                category="General"
            )
        )
        
    return extracted
