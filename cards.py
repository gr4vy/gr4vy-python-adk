USER_NAME = "John Lunn"

CARDS = [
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


def get_cards() -> list[dict]:
    """Return cards with sensitive fields stripped."""
    return [
        {
            "id": c["id"],
            "brand": c["brand"],
            "last_four": c["last_four"],
            "expiry_month": c["expiry_month"],
            "expiry_year": c["expiry_year"],
        }
        for c in CARDS
    ]


def get_card_by_id(card_id: str) -> dict | None:
    for c in CARDS:
        if c["id"] == card_id:
            return c
    return None
