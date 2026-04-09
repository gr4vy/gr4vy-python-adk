from firebase_client import ensure_user_exists

MOCK_CARDS = [
    {
        "id": "card-1",
        "brand": "Visa",
        "last_four": "1111",
        "expiry_month": 12,
        "expiry_year": 2034,
        "number": "4111111111111111",
        "cvv": "123",
    },
    {
        "id": "card-2",
        "brand": "Mastercard",
        "last_four": "4444",
        "expiry_month": 11,
        "expiry_year": 2033,
        "number": "5555555555554444",
        "cvv": "345",
    },
]


def _get_user_cards(email: str) -> list[dict]:
    """Return raw card list from Firestore, falling back to mock cards."""
    user = ensure_user_exists(email)
    cards = [c for c in user.get("cards", []) if c.get("id")]
    return cards if cards else MOCK_CARDS


def get_cards(email: str) -> list[dict]:
    """Return cards for a user with sensitive fields stripped."""
    return [
        {
            "id": card.get("id"),
            "brand": card.get("brand"),
            "last_four": card.get("last_four"),
            "expiry_month": card.get("expiry_month"),
            "expiry_year": card.get("expiry_year"),
        }
        for card in _get_user_cards(email)
    ]


def get_card_by_id(email: str, card_id: str) -> dict | None:
    """Return full card data (including sensitive fields) for internal use."""
    for card in _get_user_cards(email):
        if card.get("id") == card_id:
            return card
    return None
