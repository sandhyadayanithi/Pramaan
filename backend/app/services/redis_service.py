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
_memory_store: Dict[str, str] = {}


def get_redis_client() -> Optional[redis.Redis]:
    global _redis_client
    if _redis_client is None:
        try:
            client = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                db=REDIS_DB,
                password=REDIS_PASSWORD,
                decode_responses=True,
                socket_connect_timeout=1,
            )
            # Quick check if server is reachable
            client.ping()
            _redis_client = client
            logger.info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
        except Exception:
            _redis_client = None
            logger.info("Redis server not reachable; using in-memory session store.")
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
    key = get_redis_key(session_id)
    payload = {
        "session_id": session_id,
        "device_id": device_id,
        "raw_configuration": raw_config_data,
        "stored_at_ttl_seconds": ttl_seconds,
    }
    serialized_payload = json.dumps(payload)

    client = get_redis_client()
    if client:
        try:
            client.setex(key, ttl_seconds, serialized_payload)
            logger.info(f"Stored raw configuration in Redis for session '{session_id}'")
            return session_id
        except Exception as err:
            logger.warning(f"Redis write failed ({err}); falling back to in-memory store.")

    _memory_store[key] = serialized_payload
    logger.info(f"Stored raw configuration in memory for session '{session_id}'")
    return session_id


def get_session_configuration(session_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve raw device configuration from Redis or in-memory store by session ID."""
    key = get_redis_key(session_id)
    raw_data = None

    client = get_redis_client()
    if client:
        try:
            raw_data = client.get(key)
        except Exception:
            raw_data = None

    if not raw_data:
        raw_data = _memory_store.get(key)

    if not raw_data:
        logger.warning(f"No active session configuration found for session '{session_id}'")
        return None

    parsed_data = json.loads(raw_data)
    parsed_data["ttl_remaining_seconds"] = 3600
    return parsed_data


def delete_session_configuration(session_id: str) -> bool:
    """Explicitly delete/expire session data from Redis or in-memory store."""
    key = get_redis_key(session_id)
    deleted = False

    client = get_redis_client()
    if client:
        try:
            count = client.delete(key)
            if count > 0:
                deleted = True
        except Exception:
            pass

    if key in _memory_store:
        del _memory_store[key]
        deleted = True

    return deleted

