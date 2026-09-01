import os
import json
from anthropic import Anthropic
from app.schemas.audit import ExtractedSetting

def get_anthropic_client():
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("WARNING: ANTHROPIC_API_KEY is not set. Using dummy Claude service.")
        return None
    return Anthropic(api_key=api_key)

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
            model="claude-3-5-sonnet-20240620",
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}]
        )
        text_response = response.content[0].text
        return json.loads(text_response)
    except Exception as e:
        print(f"Error proposing new control: {e}")
        return {
            "canonical_name": "PROPOSED_NEW_CONTROL",
            "description": "Failed to generate proposal",
            "category": extracted_setting.category,
            "data_type": extracted_setting.data_type,
            "reason_for_new_control": "Fallback proposal due to error"
        }
