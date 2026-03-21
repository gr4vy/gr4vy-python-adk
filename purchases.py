import os
import uuid
from datetime import datetime, timezone

from gr4vy import Gr4vy
from gr4vy import auth

import logging

from cards import get_card_by_id
from firebase_client import ensure_user_exists
from products import get_product_by_id

logger = logging.getLogger(__name__)

GR4VY_ID = os.environ.get("GR4VY_ID")
PLANTLY_PRIVATE_KEY = os.environ.get("PLANTLY_PRIVATE_KEY") or os.environ.get("GR4VY_PRIVATE_KEY")
GOOD_PLANTS_PRIVATE_KEY = os.environ.get("GOOD_PLANTS_PRIVATE_KEY")
PLANT_SHOP_PRIVATE_KEY = os.environ.get("PLANT_SHOP_PRIVATE_KEY")


def generate_embed_token(buyer_id: str, amount: int, currency: str = "USD") -> str:
    """Generate a Gr4vy Embed token for client-side checkout.

    Args:
        buyer_id: The Gr4vy buyer ID.
        amount: Transaction amount in smallest currency unit (cents).
        currency: ISO 4217 currency code.

    Returns:
        A signed JWT token for Gr4vy Embed.
    """
    private_key = PLANTLY_PRIVATE_KEY
    if not private_key:
        raise ValueError("Private key must be set")

    embed_params = {
        "amount": amount,
        "currency": currency,
        "buyer_id": buyer_id,
    }

    return auth.get_embed_token(private_key, embed_params=embed_params)


def create_buyer(buyer_name: str, shop_name: str) -> str:
    """Create a Gr4vy buyer and return the buyer ID."""
    private_key = PLANTLY_PRIVATE_KEY
    if shop_name == "Good Plants":
        private_key = GOOD_PLANTS_PRIVATE_KEY
    elif shop_name == "Plant Shop":
        private_key = PLANT_SHOP_PRIVATE_KEY

    if not GR4VY_ID or not private_key:
        raise ValueError("GR4VY_ID and private key must be set")

    gr4vy_client = Gr4vy(
        id=GR4VY_ID,
        server="sandbox",
        bearer_auth=auth.with_token(private_key),
    )

    res = gr4vy_client.buyers.create(display_name=buyer_name)
    logger.info("Created Gr4vy buyer: id=%s, name=%s", res.id, buyer_name)
    return res.id


# In-memory store for pending tokens awaiting 2FA verification
_pending_tokens: dict[str, dict] = {}


def generate_token(email: str, card_id: str) -> dict:
    """Generate a one-time payment token for a card and trigger mock 2FA.

    Returns a token ID and a mock 2FA code (in production, this would be
    sent via SMS/email — here we return it directly for demo purposes).
    """
    card = get_card_by_id(email, card_id)
    if not card:
        raise ValueError(f"Card not found: {card_id}")

    token_id = f"tok_{uuid.uuid4().hex[:16]}"

    _pending_tokens[token_id] = {
        "email": email,
        "card_id": card_id,
        "verified": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    return {
        "token_id": token_id,
        "card": f"{card['brand']} ending in {card['last_four']}",
        "message": "A 2FA verification code has been sent to your phone. Please provide the 6-digit code to proceed.",
    }


def verify_token(token_id: str, verification_code: str) -> dict:
    """Verify the 2FA code for a payment token."""
    token_data = _pending_tokens.get(token_id)
    if not token_data:
        raise ValueError(f"Token not found or expired: {token_id}")

    if token_data["verified"]:
        raise ValueError("Token already verified")

    if not (len(verification_code) == 6 and verification_code.isdigit()):
        raise ValueError("Verification code must be exactly 6 digits")

    if verification_code == "123456":
        raise ValueError("Invalid verification code")

    token_data["verified"] = True

    return {
        "token_id": token_id,
        "status": "verified",
        "message": "2FA verified. Token is ready for purchase.",
    }


def create_purchase(
    token_id: str,
    product_id: str,
    quantity: int = 1,
    currency: str = "USD",
) -> dict:
    """Create a transaction via Gr4vy using a verified payment token."""
    token_data = _pending_tokens.get(token_id)
    if not token_data:
        raise ValueError(f"Token not found or expired: {token_id}")

    if not token_data["verified"]:
        raise ValueError("Token has not been verified via 2FA")

    product = get_product_by_id(product_id)
    if not product:
        raise ValueError(f"Product not found: {product_id}")

    if quantity < 1:
        raise ValueError("Quantity must be at least 1")

    email = token_data["email"]
    card = get_card_by_id(email, token_data["card_id"])
    if not card:
        raise ValueError("Card associated with token not found")

    user = ensure_user_exists(email)
    buyer_id = user.get("buyer_id")
    if not buyer_id:
        raise ValueError("No buyer_id configured for this user")

    unit_amount = int(product["price"] * 100)  # Convert to cents
    total_amount = unit_amount * quantity

    gr4vy_id = os.environ.get("GR4VY_ID")
    private_key = os.environ.get("GR4VY_PRIVATE_KEY")
    merchant_account_id = os.environ.get("GR4VY_MERCHANT_ACCOUNT_ID")

    if not gr4vy_id or not private_key:
        raise ValueError("GR4VY_ID and GR4VY_PRIVATE_KEY must be set")

    gr4vy_client = Gr4vy(
        id=gr4vy_id,
        server="sandbox",
        merchant_account_id=merchant_account_id,
        bearer_auth=auth.with_token(private_key),
    )

    expiration_date = f"{card['expiry_month']:02d}/{card['expiry_year'] % 100:02d}"

    res = gr4vy_client.transactions.create(
        amount=total_amount,
        currency=currency,
        intent="capture",
        metadata={"api_caller": "agent"},
        buyer_id=buyer_id,
        payment_method={
            "expiration_date": expiration_date,
            "number": card["number"],
            "method": "card",
            "security_code": card["cvv"],
        },
        cart_items=[
            {
                "name": product["name"],
                "quantity": quantity,
                "unit_amount": unit_amount,
            }
        ]
    )

    # Clean up used token
    del _pending_tokens[token_id]

    return {
        "transaction_id": res.id,
        "status": res.status,
        "amount": f"${total_amount / 100:.2f}",
        "product": product["name"],
        "quantity": quantity,
        "card": f"{card['brand']} ending in {card['last_four']}",
    }


def process_payment(
    email: str,
    card_id: str,
    items: list[dict],
    currency: str = "USD",
) -> dict:
    """Process payment in a single step (used by checkout widget).

    Args:
        email: Authenticated user's email.
        card_id: ID of the card to charge.
        items: List of cart items with product_id, name, price, quantity.
        currency: Currency code.

    Returns:
        Transaction result from Gr4vy.
    """
    card = get_card_by_id(email, card_id)
    if not card:
        raise ValueError(f"Card not found: {card_id}")

    user = ensure_user_exists(email)
    buyer_id = user.get("buyer_id")
    if not buyer_id:
        raise ValueError("No buyer_id configured for this user")

    # Build cart items and compute total
    cart_items = []
    total_amount = 0
    for item in items:
        product = get_product_by_id(item["product_id"])
        if not product:
            raise ValueError(f"Product not found: {item['product_id']}")
        qty = item.get("quantity", 1)
        unit_amount = int(product["price"] * 100)
        cart_items.append({
            "name": product["name"],
            "quantity": qty,
            "unit_amount": unit_amount,
        })
        total_amount += unit_amount * qty

    if total_amount <= 0:
        raise ValueError("Cart is empty")

    gr4vy_id = os.environ.get("GR4VY_ID")
    private_key = os.environ.get("GR4VY_PRIVATE_KEY")
    merchant_account_id = os.environ.get("GR4VY_MERCHANT_ACCOUNT_ID")

    if not gr4vy_id or not private_key:
        raise ValueError("GR4VY_ID and GR4VY_PRIVATE_KEY must be set")

    gr4vy_client = Gr4vy(
        id=gr4vy_id,
        server="sandbox",
        merchant_account_id=merchant_account_id,
        bearer_auth=auth.with_token(private_key),
    )

    expiration_date = f"{card['expiry_month']:02d}/{card['expiry_year'] % 100:02d}"

    logger.info(
        "Processing payment: buyer=%s, card=%s %s, amount=%d %s, items=%d",
        buyer_id, card.get("brand"), card.get("last_four"),
        total_amount, currency, len(cart_items),
    )

    res = gr4vy_client.transactions.create(
        amount=total_amount,
        currency=currency,
        intent="capture",
        metadata={"api_caller": "agent"},
        buyer_id=buyer_id,
        payment_method={
            "expiration_date": expiration_date,
            "number": card["number"],
            "method": "card",
            "security_code": card["cvv"],
        },
        cart_items=cart_items,
    )

    return {
        "transaction_id": res.id,
        "status": res.status,
        "amount": f"${total_amount / 100:.2f}",
        "items": [ci["name"] for ci in cart_items],
        "card": f"{card['brand']} ending in {card['last_four']}",
    }
