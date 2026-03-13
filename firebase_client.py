from datetime import datetime, timezone

from google.cloud import firestore

_db = None


def get_db() -> firestore.Client:
    """Return a singleton Firestore client."""
    global _db
    if _db is None:
        _db = firestore.Client()
    return _db


def ensure_user_exists(email: str) -> dict:
    """Create user document on first login if it doesn't exist.

    Returns the user document data.
    """
    db = get_db()
    user_ref = db.collection("users").document(email)
    doc = user_ref.get()

    if doc.exists:
        return doc.to_dict()

    user_data = {
        "email": email,
        "buyer_id": "",
        "cards": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    user_ref.set(user_data)
    return user_data
