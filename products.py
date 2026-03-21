PRODUCTS = [
    {
        "id": "aloe-vera",
        "name": "Aloe Vera",
        "category": "Top Rated",
        "price": 14.99,
        "description": "Low-maintenance succulent with air-purifying qualities",
    },
    {
        "id": "monstera",
        "name": "Monstera Deliciosa",
        "category": "Top Rated",
        "price": 34.99,
        "description": "Iconic split-leaf tropical plant, thrives in indirect light",
    },
    {
        "id": "snake-plant",
        "name": "Snake Plant",
        "category": "Top Rated",
        "price": 24.99,
        "description": "Nearly indestructible, perfect for beginners and low light",
    },
    {
        "id": "pothos",
        "name": "Golden Pothos",
        "category": "Essentials",
        "price": 12.99,
        "description": "Fast-growing trailing vine, great for shelves and hangers",
    },
    {
        "id": "peace-lily",
        "name": "Peace Lily",
        "category": "Essentials",
        "price": 18.99,
        "description": "Elegant blooming plant that thrives in shade",
    },
    {
        "id": "cactus",
        "name": "Barrel Cactus",
        "category": "Essentials",
        "price": 9.99,
        "description": "Compact desert cactus, needs minimal watering",
    },
    {
        "id": "pruning-shears",
        "name": "Pruning Shears",
        "category": "Accessories",
        "price": 16.99,
        "description": "Sharp stainless steel shears for trimming and shaping",
    },
    {
        "id": "watering-can",
        "name": "Watering Can",
        "category": "Accessories",
        "price": 22.99,
        "description": "1.5L copper-finish can with long spout for precise watering",
    },
    {
        "id": "ceramic-pot",
        "name": "Ceramic Planter Pot",
        "category": "Accessories",
        "price": 19.99,
        "description": "Minimalist white ceramic pot with drainage hole and saucer",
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
