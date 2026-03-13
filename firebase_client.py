import os

from google.cloud import firestore

_db = None


def get_db() -> firestore.Client:
    """Return a singleton Firestore client."""
    global _db
    if _db is None:
        _db = firestore.Client()
    return _db


def seed_cards_for_user(email: str) -> None:
    """Seed default cards for a user if they have none yet."""
    db = get_db()
    cards_ref = db.collection("users").document(email).collection("cards")

    # Only seed if the user has no cards
    existing = list(cards_ref.limit(1).stream())
    if existing:
        return

    default_cards = [
        {
            "id": "card-1",
            "brand": "Visa",
            "number": "4111111111111111",
            "last_four": "1111",
            "expiry_month": 12,
            "expiry_year": 2034,
            "cvv": "123",
        },
        {
            "id": "card-2",
            "brand": "Mastercard",
            "number": "5555555555554444",
            "last_four": "4444",
            "expiry_month": 11,
            "expiry_year": 2033,
            "cvv": "234",
        },
    ]

    for card in default_cards:
        cards_ref.document(card["id"]).set(card)
