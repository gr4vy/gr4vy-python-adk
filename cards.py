from firebase_client import ensure_user_exists


def get_cards(email: str) -> list[dict]:
    """Return cards for a user with sensitive fields stripped."""
    user = ensure_user_exists(email)
    return [
        {
            "id": card.get("id"),
            "brand": card.get("brand"),
            "last_four": card.get("last_four"),
            "expiry_month": card.get("expiry_month"),
            "expiry_year": card.get("expiry_year"),
        }
        for card in user.get("cards", [])
        if card.get("id")
    ]


def get_card_by_id(email: str, card_id: str) -> dict | None:
    """Return full card data (including sensitive fields) for internal use."""
    user = ensure_user_exists(email)
    for card in user.get("cards", []):
        if card.get("id") == card_id:
            return card
    return None
