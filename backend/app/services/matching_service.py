from sqlalchemy.orm import Session
from app.models import SecurityControl
from app.schemas.audit import ExtractedSetting

def find_best_canonical_match(extracted_setting: ExtractedSetting, db: Session) -> dict:
    """
    Dummy semantic matching service.
    In a real implementation with pgvector, this would do a cosine similarity search
    between the embedding of `extracted_setting.security_meaning` and the embeddings
    of `SecurityControl`.
    """
    controls = db.query(SecurityControl).all()
    
    best_match = None
    highest_score = 0.0
    
    # Very basic dummy "semantic" match: keyword overlap
    words_in_meaning = set(extracted_setting.security_meaning.lower().split())
    
    for control in controls:
        score = 0.0
        
        # Check canonical name
        name_words = set(control.canonical_name.lower().split('_'))
        if words_in_meaning.intersection(name_words):
            score += 0.5
            
        # Check description
        if control.description:
            desc_words = set(control.description.lower().split())
            overlap = words_in_meaning.intersection(desc_words)
            score += min(len(overlap) * 0.1, 0.4)
            
        if score > highest_score:
            highest_score = score
            best_match = control

    # Threshold for a "good" match
    confidence_threshold = 0.4

    if best_match and highest_score >= confidence_threshold:
        return {
            "match_found": True,
            "control": best_match,
            "confidence": min(highest_score, 0.99) # Cap at 0.99
        }
    else:
        return {
            "match_found": False,
            "control": None,
            "confidence": highest_score
        }
