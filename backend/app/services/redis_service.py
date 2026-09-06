import json
import logging
import os
from typing import Any, Dict, Optional
import redis
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Defaults match the ``redis`` service in the repository's docker-compose.yml. The port
# and password are deliberately not Redis' defaults so the app only ever talks to its own
# container, never to some other project's Redis that happens to be on 6379.
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6380))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "pramaan")

_redis_client: Optional[redis.Redis] = None
_memory_store: Dict[str, str] = {}

# Why the last connection attempt failed, for callers that need to explain themselves.
_last_connect_error: Optional[str] = None


def get_redis_client() -> Optional[redis.Redis]:
    """The shared Redis client, or ``None`` when the server cannot be reached.

    Returning ``None`` is a supported outcome - every caller falls back to the in-process
    store - so the failure reason is logged at WARNING with the address that was tried.
    A failed attempt is not cached, so the client recovers once Redis comes back.
    """
    global _redis_client, _last_connect_error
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
            _last_connect_error = None
            logger.info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
        except Exception as err:
            _redis_client = None
            _last_connect_error = f"{type(err).__name__}: {err}"
            logger.warning(
                "Redis at %s:%s (db %s) is not reachable (%s); using the in-process store. "
                "Set REDIS_HOST/REDIS_PORT/REDIS_PASSWORD if the server is elsewhere.",
                REDIS_HOST,
                REDIS_PORT,
                REDIS_DB,
                _last_connect_error,
            )
    return _redis_client


def redis_status() -> Dict[str, Any]:
    """Whether Redis is currently usable, and why not if it is not."""
    client = get_redis_client()
    return {
        "connected": client is not None,
        "host": REDIS_HOST,
        "port": REDIS_PORT,
        "db": REDIS_DB,
        "error": _last_connect_error,
    }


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


# ---------------------------------------------------------------------------
# Normalized evidence — temporary, session-scoped, NEVER written to PostgreSQL
# ---------------------------------------------------------------------------

def get_evidence_key(session_id: str) -> str:
    return f"session:{session_id}:evidence"


def store_normalized_evidence(
    session_id: str,
    evidence_list: list,
    ttl_seconds: int = 3600,
) -> None:
    """Persist the normalized-evidence list for one audit run in Redis.

    The list contains dicts serialisable from ``NormalizedEvidence``.  It is
    keyed by session and expires with the same TTL as the raw configuration so
    both artefacts disappear together.  Nothing here touches PostgreSQL.
    """
    key = get_evidence_key(session_id)
    serialized = json.dumps(evidence_list)

    client = get_redis_client()
    if client:
        try:
            client.setex(key, ttl_seconds, serialized)
            logger.info(
                f"Stored {len(evidence_list)} evidence record(s) in Redis for session '{session_id}'"
            )
            return
        except Exception as err:
            logger.warning(f"Redis evidence write failed ({err}); falling back to in-memory store.")

    _memory_store[key] = serialized
    logger.info(
        f"Stored {len(evidence_list)} evidence record(s) in memory for session '{session_id}'"
    )


def get_normalized_evidence(session_id: str) -> list:
    """Retrieve the normalized evidence list for a session, or an empty list."""
    key = get_evidence_key(session_id)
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
        return []

    return json.loads(raw_data)
