import logging
import os
from datetime import datetime, timezone

from google.cloud import firestore

logger = logging.getLogger(__name__)

_db = None

FIRESTORE_PROJECT = os.environ.get("FIRESTORE_PROJECT", "agentic-7125")


def get_db() -> firestore.Client:
    """Return a singleton Firestore client."""
    global _db
    if _db is None:
        _db = firestore.Client(project=FIRESTORE_PROJECT)
    return _db


def ensure_user_exists(email: str) -> dict:
    """Create user document on first login if it doesn't exist.

    Returns the user document data.
    """
    logger.info("ensure_user_exists called for email=%s, project=%s", email, FIRESTORE_PROJECT)
    try:
        db = get_db()
        user_ref = db.collection("users").document(email)
        doc = user_ref.get()

        if doc.exists:
            logger.info("User %s already exists in Firestore", email)
            return doc.to_dict()

        user_data = {
            "email": email,
            "buyer_id": "",
            "cards": [],
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        user_ref.set(user_data)
        logger.info("Created new user document for %s", email)
        return user_data
    except Exception:
        logger.exception("Failed to ensure user exists for %s", email)
        raise


def update_buyer_id(email: str, buyer_id: str) -> None:
    """Store the Gr4vy buyer ID on the user document."""
    db = get_db()
    db.collection("users").document(email).update({"buyer_id": buyer_id})
