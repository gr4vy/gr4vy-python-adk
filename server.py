import os
from typing import Optional

from dotenv import load_dotenv
from fastmcp import FastMCP

from cards import get_cards
from products import get_products
from purchases import create_purchase, generate_token, verify_token

load_dotenv()

mcp = FastMCP(name="Plantly")


@mcp.tool
def list_products(category: Optional[str] = None) -> list[dict]:
    """List available Plantly products.

    Args:
        category: Optional filter by category (Top Rated, Essentials, Accessories).
    """
    return get_products(category)


@mcp.tool
def list_cards() -> list[dict]:
    """List stored credit/debit cards."""
    return get_cards()


@mcp.tool
def checkout_tokenize(card_id: str) -> dict:
    """Step 1 of checkout: Generate a one-time payment token for a card.

    This triggers a 2FA verification. The returned verification_code must
    be confirmed via checkout_verify before the purchase can proceed.

    Args:
        card_id: The ID of the stored card (e.g. "card-1").
    """
    try:
        return generate_token(card_id)
    except ValueError as e:
        return {"status": "error", "message": str(e)}


@mcp.tool
def checkout_verify(token_id: str, verification_code: str) -> dict:
    """Step 2 of checkout: Verify the 2FA code for the payment token.

    Args:
        token_id: The token ID returned from checkout_tokenize.
        verification_code: The 6-digit code to verify.
    """
    try:
        return verify_token(token_id, verification_code)
    except ValueError as e:
        return {"status": "error", "message": str(e)}


@mcp.tool
def checkout_purchase(
    token_id: str,
    product_id: str,
    quantity: int = 1,
    currency: str = "USD",
) -> dict:
    """Step 3 of checkout: Complete the purchase using a verified token.

    Charges the card via Gr4vy and returns the transaction result.

    Args:
        token_id: The verified token ID from checkout_verify.
        product_id: The ID of the product to purchase (e.g. "aloe", "cactus").
        quantity: Number of items to purchase (default 1).
        currency: Currency code (default "USD").
    """
    try:
        return create_purchase(token_id, product_id, quantity, currency)
    except ValueError as e:
        return {"status": "error", "message": str(e)}


def main():
    mcp.run(
        transport="http",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
