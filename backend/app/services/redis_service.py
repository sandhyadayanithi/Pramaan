import json
import logging
import os
from typing import Any, Dict, Optional
import redis
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", None)

_redis_client: Optional[redis.Redis] = None


def get_redis_client() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        logger.info(f"Connecting to Redis at {REDIS_HOST}:{REDIS_PORT} (DB {REDIS_DB})")
        _redis_client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            db=REDIS_DB,
            password=REDIS_PASSWORD,
            decode_responses=True,
        )
    return _redis_client


def get_redis_key(session_id: str) -> str:
    return f"session:{session_id}:raw_config"


def store_raw_configuration(
    session_id: str,
    device_id: str,
    raw_config_data: Dict[str, Any],
    ttl_seconds: int = 3600,
) -> str:
    """Store raw device configuration in Redis under session-scoped key with TTL."""
    client = get_redis_client()
    key = get_redis_key(session_id)

    payload = {
        "session_id": session_id,
        "device_id": device_id,
        "raw_configuration": raw_config_data,
        "stored_at_ttl_seconds": ttl_seconds,
    }

    serialized_payload = json.dumps(payload)
    client.setex(key, ttl_seconds, serialized_payload)
    logger.info(f"Stored raw configuration for device '{device_id}' under session '{session_id}' with TTL={ttl_seconds}s")
    return session_id


def get_session_configuration(session_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve raw device configuration from Redis by session ID."""
    client = get_redis_client()
    key = get_redis_key(session_id)

    raw_data = client.get(key)
    if not raw_data:
        logger.warning(f"No active session configuration found in Redis for session '{session_id}' (may be expired or deleted)")
        return None

    ttl_remaining = client.ttl(key)
    parsed_data = json.loads(raw_data)
    parsed_data["ttl_remaining_seconds"] = ttl_remaining
    return parsed_data


def delete_session_configuration(session_id: str) -> bool:
    """Explicitly delete/expire session data from Redis once workflow completes."""
    client = get_redis_client()
    key = get_redis_key(session_id)

    deleted_count = client.delete(key)
    if deleted_count > 0:
        logger.info(f"Successfully deleted Redis session data for session '{session_id}'")
        return True
    logger.warning(f"Session data for '{session_id}' was not found in Redis to delete")
    return False
