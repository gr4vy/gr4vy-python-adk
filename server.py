import logging
import os
from typing import Optional

from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.server.dependencies import get_access_token
from key_value.aio.stores.memory import MemoryStore

logging.basicConfig(level=logging.DEBUG)
logging.getLogger("fastmcp").setLevel(logging.DEBUG)
logging.getLogger("mcp").setLevel(logging.DEBUG)

from cards import get_cards
from products import get_products
from purchases import create_purchase, generate_token, verify_token

load_dotenv()

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")

# Google OAuth proxy — acts as the authorization server for ChatGPT.
# ChatGPT discovers this via /.well-known/oauth-protected-resource,
# registers dynamically, then redirects the user through Google sign-in.
auth_provider = GoogleProvider(
    client_id=os.environ["GOOGLE_CLIENT_ID"],
    client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
    base_url=BASE_URL,
    required_scopes=[
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
    ],
    # ChatGPT redirect URIs
    allowed_client_redirect_uris=[
        "https://chatgpt.com/connector/oauth/*",
        "https://platform.openai.com/apps-manage/oauth",
        "https://chatgpt.com/connector_platform_oauth_redirect",
    ],
    # Use in-memory storage (avoids filesystem issues on Cloud Run)
    client_storage=MemoryStore(),
    # Skip the proxy consent screen — user still sees Google's consent.
    # This also avoids issues with multi-instance Cloud Run where the
    # consent page hits a different instance than the one that registered the client.
    require_authorization_consent=False,
)

mcp = FastMCP(name="Plantly", auth=auth_provider)


def _get_email() -> str:
    """Extract user email from the current OAuth access token."""
    token = get_access_token()
    if not token:
        raise ValueError("Not authenticated")
    email = token.claims.get("email")
    if not email:
        raise ValueError("No email found in token")
    return email


@mcp.tool
def list_products(category: Optional[str] = None) -> list[dict]:
    """List available Plantly products.

    Args:
        category: Optional filter by category (Top Rated, Essentials, Accessories).
    """
    return get_products(category)


@mcp.tool
def list_cards() -> list[dict]:
    """List stored credit/debit cards for the authenticated user."""
    email = _get_email()
    return get_cards(email)


@mcp.tool
def checkout_tokenize(card_id: str) -> dict:
    """Step 1 of checkout: Generate a one-time payment token for a card.

    This triggers a 2FA verification. The returned verification_code must
    be confirmed via checkout_verify before the purchase can proceed.

    Args:
        card_id: The ID of the stored card (e.g. "card-1").
    """
    email = _get_email()
    try:
        return generate_token(email, card_id)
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
