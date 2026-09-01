import logging
from sqlalchemy.orm import Session
from app.models import SecurityControl
from app.schemas.audit import ExtractedSetting

logger = logging.getLogger(__name__)

DEFAULT_CANONICAL_CONTROLS = [
    SecurityControl(
        control_id="CTRL-SSH-01",
        canonical_name="SSH_ENABLED",
        description="SSH management protocol is enabled for secure encrypted administration",
        category="Access Control",
        data_type="boolean",
    ),
    SecurityControl(
        control_id="CTRL-TELNET-02",
        canonical_name="TELNET_DISABLED",
        description="Telnet protocol is disabled to prevent cleartext credential transmission",
        category="Access Control",
        data_type="boolean",
    ),
    SecurityControl(
        control_id="CTRL-SNMP-03",
        canonical_name="SNMP_V3_REQUIRED",
        description="SNMP v3 required with SHA authentication and AES privacy encryption",
        category="Monitoring",
        data_type="boolean",
    ),
    SecurityControl(
        control_id="CTRL-LOG-04",
        canonical_name="LOGGING_ENABLED",
        description="Syslog security event logging enabled and forwarded to SIEM",
        category="Auditing",
        data_type="boolean",
    ),
]

MATCHING_THRESHOLD = 0.5

def find_best_canonical_match(extracted_setting: ExtractedSetting, db: Session) -> dict:
    """
    Dummy semantic matching service.
    In a real implementation with pgvector, this would do a cosine similarity search
    between the embedding of `extracted_setting.security_meaning` and the embeddings
    of `SecurityControl`.
    """
    controls = []
    try:
        controls = db.query(SecurityControl).all()
    except Exception as err:
        logger.warning(f"Database query for SecurityControl failed ({err}). Using standard dictionary fallback.")

    if not controls:
        controls = DEFAULT_CANONICAL_CONTROLS

    best_match = None
    highest_score = 0.0

    words_in_meaning = set(extracted_setting.security_meaning.lower().split())

    for control in controls:
        score = 0.0

        # Check canonical name overlap
        name_words = set(control.canonical_name.lower().split('_'))
        if words_in_meaning.intersection(name_words):
            score += 0.5

        # Check description overlap
        if control.description:
            desc_words = set(control.description.lower().split())
            overlap = words_in_meaning.intersection(desc_words)
            score += min(len(overlap) * 0.1, 0.4)

        if score > highest_score:
            highest_score = score
            best_match = control

    confidence_threshold = 0.4

    if best_match and highest_score >= MATCHING_THRESHOLD:
        return {
            "match_found": True,
            "control": best_match,
            "confidence": min(highest_score, 0.99),
        }
    else:
        return {
            "match_found": False,
            "control": None,
            "confidence": highest_score,
        }

