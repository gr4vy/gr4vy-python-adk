from firebase_client import get_db, seed_cards_for_user


def get_cards(email: str) -> list[dict]:
    """Return cards for a user with sensitive fields stripped."""
    seed_cards_for_user(email)
    db = get_db()
    cards_ref = db.collection("users").document(email).collection("cards")
    return [
        {
            "id": doc.id,
            "brand": doc.get("brand"),
            "last_four": doc.get("last_four"),
            "expiry_month": doc.get("expiry_month"),
            "expiry_year": doc.get("expiry_year"),
        }
        for doc in cards_ref.stream()
    ]


def get_card_by_id(email: str, card_id: str) -> dict | None:
    """Return full card data (including sensitive fields) for internal use."""
    seed_cards_for_user(email)
    db = get_db()
    doc = (
        db.collection("users")
        .document(email)
        .collection("cards")
        .document(card_id)
        .get()
    )
    if doc.exists:
        return doc.to_dict()
    return None
