PRODUCTS = [
    {
        "id": "aloe",
        "name": "Aloe",
        "category": "Top Rated",
        "price": 10.00,
        "description": "Perfect for the home office",
    },
    {
        "id": "leaf",
        "name": "Leaf",
        "category": "Top Rated",
        "price": 45.00,
        "description": "Perfect for the home office",
    },
    {
        "id": "tree",
        "name": "Tree",
        "category": "Top Rated",
        "price": 12.00,
        "description": "Perfect for the home office",
    },
    {
        "id": "cactus",
        "name": "Cactus",
        "category": "Essentials",
        "price": 7.00,
        "description": "Perfect for the home office",
    },
    {
        "id": "succulent",
        "name": "Succulent",
        "category": "Essentials",
        "price": 8.00,
        "description": "Perfect for the home office",
    },
    {
        "id": "leafy",
        "name": "Leafy",
        "category": "Essentials",
        "price": 0.01,
        "description": "Perfect for the home office",
    },
    {
        "id": "gloves",
        "name": "Gloves",
        "category": "Accessories",
        "price": 200.00,
        "description": "Perfect for the home office",
    },
    {
        "id": "trowel",
        "name": "Trowel",
        "category": "Accessories",
        "price": 219.03,
        "description": "Perfect for the home office",
    },
    {
        "id": "water-can",
        "name": "Water Can",
        "category": "Accessories",
        "price": 200.02,
        "description": "Perfect for the home office",
    },
]


def get_products(category: str | None = None) -> list[dict]:
    if category:
        return [p for p in PRODUCTS if p["category"].lower() == category.lower()]
    return PRODUCTS


def get_product_by_id(product_id: str) -> dict | None:
    for p in PRODUCTS:
        if p["id"] == product_id:
            return p
    return None
