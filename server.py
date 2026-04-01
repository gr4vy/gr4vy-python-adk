import logging
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.server.dependencies import get_access_token
from fastmcp.tools.tool import ToolResult
from key_value.aio.stores.firestore import FirestoreStore
from mcp.server.auth.provider import AccessToken, AuthorizationParams, AuthorizeError
from mcp.shared.auth import OAuthClientInformationFull
from mcp.types import TextContent

logging.basicConfig(level=logging.DEBUG)
logging.getLogger("fastmcp").setLevel(logging.DEBUG)
logging.getLogger("mcp").setLevel(logging.DEBUG)

from cards import get_cards
from firebase_client import ensure_user_exists, update_buyer_id
from products import get_products
from purchases import create_buyer, create_purchase, generate_embed_token, generate_token, process_payment, verify_token

load_dotenv()

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")


class PatchedGoogleProvider(GoogleProvider):
    """GoogleProvider with a workaround for the 'invalid_target' pydantic crash.

    FastMCP raises AuthorizeError(error="invalid_target") when the resource
    parameter doesn't match, but "invalid_target" isn't in the MCP SDK's
    AuthorizationErrorCode literal, causing pydantic to crash when serializing
    the error response.  We intercept it and re-raise as "invalid_request".
    """

    async def authorize(
        self,
        client: OAuthClientInformationFull,
        params: AuthorizationParams,
    ) -> str:
        try:
            return await super().authorize(client, params)
        except AuthorizeError as e:
            if e.error == "invalid_target":
                raise AuthorizeError(
                    error="invalid_request",
                    error_description=e.error_description
                    or "Resource does not match this server",
                ) from e
            raise

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Override to add diagnostic logging for auth failures."""
        _log = logging.getLogger("plantly.auth")
        _log.info("=== TOKEN VALIDATION START ===")
        _log.info("Token (first 40 chars): %s...", token[:40] if token else "EMPTY")

        # Step 1: verify JWT
        try:
            payload = self.jwt_issuer.verify_token(token)
            _log.info("Step 1 OK: JWT verified, jti=%s", payload.get("jti", "?")[:16])
        except Exception as e:
            _log.error("Step 1 FAILED: JWT verification error: %s", e)
            return None

        jti = payload["jti"]

        # Step 2: JTI mapping lookup
        jti_mapping = await self._jti_mapping_store.get(key=jti)
        if not jti_mapping:
            _log.error("Step 2 FAILED: JTI mapping not found for jti=%s", jti[:16])
            return None
        _log.info("Step 2 OK: JTI maps to upstream_token_id=%s", jti_mapping.upstream_token_id[:16])

        # Step 3: upstream token lookup
        upstream = await self._upstream_token_store.get(key=jti_mapping.upstream_token_id)
        if not upstream:
            _log.error("Step 3 FAILED: Upstream token not found for id=%s", jti_mapping.upstream_token_id[:16])
            return None
        _log.info("Step 3 OK: Got upstream token, expires_at=%s", upstream.expires_at)

        # Step 4: get verification token
        verification_token = self._get_verification_token(upstream)
        if verification_token is None:
            _log.error("Step 4 FAILED: No verification token available")
            return None
        _log.info("Step 4 OK: Have verification token (first 20 chars): %s...", verification_token[:20])

        # Step 5: validate with Google API
        validated = await self._token_validator.verify_token(verification_token)
        if not validated:
            _log.error("Step 5 FAILED: Google token validation returned None")
            return None
        _log.info("Step 5 OK: Google validated, claims=%s", list(validated.claims.keys()))

        # Apply upstream token fixup (same as parent)
        if verification_token != upstream.access_token:
            validated = validated.model_copy(
                update={
                    "token": upstream.access_token,
                    "scopes": upstream.scope.split() if upstream.scope else validated.scopes,
                    "expires_at": int(upstream.expires_at),
                }
            )

        _log.info("=== TOKEN VALIDATION SUCCESS ===")
        return validated

# Load widget HTML files
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
CATALOG_HTML = (ASSETS_DIR / "product-catalog.html").read_text(encoding="utf-8")
CART_HTML = (ASSETS_DIR / "shopping-cart.html").read_text(encoding="utf-8")
CHECKOUT_HTML = (ASSETS_DIR / "checkout.html").read_text(encoding="utf-8")

CATALOG_URI = "ui://widget/product-catalog.html"
CART_URI = "ui://widget/shopping-cart.html"
CHECKOUT_URI = "ui://widget/checkout.html"
WIDGET_MIME = "text/html+skybridge"

# Google OAuth proxy — acts as the authorization server for ChatGPT.
# ChatGPT discovers this via /.well-known/oauth-protected-resource,
# registers dynamically, then redirects the user through Google sign-in.
auth_provider = PatchedGoogleProvider(
    client_id=os.environ["GOOGLE_CLIENT_ID"],
    client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
    base_url=BASE_URL,
    required_scopes=[
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    ],
    # ChatGPT redirect URIs
    allowed_client_redirect_uris=[
        "https://chatgpt.com/connector/oauth/*",
        "https://platform.openai.com/apps-manage/oauth",
        "https://chatgpt.com/connector_platform_oauth_redirect",
    ],
    # Persist OAuth state in Firestore so it survives across Cloud Run instances
    client_storage=FirestoreStore(project=os.environ.get("FIRESTORE_PROJECT", "agentic-7125")),
    # Skip the proxy consent screen — user still sees Google's consent.
    # This also avoids issues with multi-instance Cloud Run where the
    # consent page hits a different instance than the one that registered the client.
    require_authorization_consent=False,
)

mcp = FastMCP(name="Plantly", auth=auth_provider)


# ── Widget Resources ─────────────────────────────────────────────────────────

@mcp.resource(CATALOG_URI, mime_type=WIDGET_MIME)
def catalog_widget() -> str:
    """Product catalog widget markup."""
    return CATALOG_HTML


@mcp.resource(CART_URI, mime_type=WIDGET_MIME)
def cart_widget() -> str:
    """Shopping cart widget markup."""
    return CART_HTML


@mcp.resource(CHECKOUT_URI, mime_type=WIDGET_MIME)
def checkout_widget() -> str:
    """Checkout widget markup."""
    return CHECKOUT_HTML


# ── Helpers ──────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)


def _get_email() -> str:
    """Extract user email from the current OAuth access token.

    Also ensures the user record and Gr4vy buyer exist on first call.
    """
    token = get_access_token()
    if not token:
        logger.warning("_get_email: no access token")
        raise ValueError("Not authenticated")
    logger.info("_get_email: token claims = %s", token.claims)
    email = token.claims.get("email")
    if not email:
        logger.warning("_get_email: no email in claims: %s", list(token.claims.keys()))
        raise ValueError("No email found in token")

    user = ensure_user_exists(email)

    if not user.get("buyer_id"):
        buyer_name = token.claims.get("name") or email.split("@")[0]
        logger.info("Creating Gr4vy buyer for %s (name=%s)", email, buyer_name)
        buyer_id = create_buyer(buyer_name, "Plantly")
        update_buyer_id(email, buyer_id)
        logger.info("Stored buyer_id=%s for %s", buyer_id, email)

    return email


def _widget_meta(template_uri: str, invoked_msg: str, email: str) -> dict:
    return {
        "openai/outputTemplate": template_uri,
        "openai/toolInvocation/invoked": invoked_msg,
        "openai/widgetSessionId": email,
        "openai/widgetAccessible": True,
    }


# ── Tools ────────────────────────────────────────────────────────────────────

@mcp.tool(
    meta={
        "openai/outputTemplate": CATALOG_URI,
        "openai/toolInvocation/invoking": "Loading products...",
        "openai/toolInvocation/invoked": "Product catalog ready",
    },
)
def list_products(category: Optional[str] = None) -> ToolResult:
    """List available Plantly products and show the interactive catalog.

    The UI widget handles all display — do NOT repeat product names, prices,
    or descriptions in your response. Just present the widget silently.

    Args:
        category: Optional filter by category (Top Rated, Essentials, Accessories).
    """
    email = _get_email()
    products = get_products(category)
    categories = sorted(set(p["category"] for p in products))

    return ToolResult(
        content=[TextContent(type="text", text=f"Showing {len(products)} products")],
        structured_content={"products": products, "categories": categories},
        meta=_widget_meta(CATALOG_URI, "Product catalog ready", email),
    )


@mcp.tool(
    meta={
        "openai/outputTemplate": CART_URI,
        "openai/toolInvocation/invoking": "Loading cart...",
        "openai/toolInvocation/invoked": "Shopping cart ready",
    },
)
def show_cart(items: list[dict]) -> ToolResult:
    """Show the shopping cart with the given items.

    The UI widget handles all display — do NOT repeat item names, quantities,
    or totals in your response. Just present the widget silently.

    Args:
        items: List of cart items, each with product_id, name, price, and quantity.
    """
    email = _get_email()
    return ToolResult(
        content=[TextContent(type="text", text=f"Cart has {len(items)} item(s)")],
        structured_content={"items": items},
        meta=_widget_meta(CART_URI, "Shopping cart ready", email),
    )


@mcp.tool(
    meta={
        "openai/outputTemplate": CHECKOUT_URI,
        "openai/toolInvocation/invoking": "Preparing checkout...",
        "openai/toolInvocation/invoked": "Checkout ready",
    },
)
def start_checkout(items: list[dict]) -> ToolResult:
    """Start the checkout process. Shows order summary and Gr4vy Embed for payment.

    This should be called when the user wants to pay for items in their cart.
    The user will enter payment details via the Gr4vy Embed widget.
    The UI widget handles all display — do NOT repeat order details or payment
    info in your response. Just present the widget silently.

    Args:
        items: List of cart items, each with product_id, name, price, and quantity.
    """
    email = _get_email()
    user = ensure_user_exists(email)
    buyer_id = user.get("buyer_id")

    # Compute total in cents
    total_amount = 0
    for item in items:
        qty = item.get("quantity", 1)
        total_amount += int(round(item["price"] * 100)) * qty

    embed_token = generate_embed_token(buyer_id, total_amount, currency="USD")

    gr4vy_id = os.environ.get("GR4VY_ID")
    merchant_account_id = os.environ.get("GR4VY_MERCHANT_ACCOUNT_ID")

    return ToolResult(
        content=[TextContent(type="text", text=f"Checkout with {len(items)} item(s)")],
        structured_content={
            "items": items,
            "embed": {
                "token": embed_token,
                "gr4vy_id": gr4vy_id,
                "buyer_id": buyer_id,
                "environment": "sandbox",
                "currency": "USD",
                "country": "US",
                "merchant_account_id": merchant_account_id,
                "amount": total_amount,
            },
        },
        meta=_widget_meta(CHECKOUT_URI, "Checkout ready", email),
    )


@mcp.tool(
    meta={
        "openai/outputTemplate": CHECKOUT_URI,
        "openai/toolInvocation/invoking": "Processing payment...",
        "openai/toolInvocation/invoked": "Payment processed",
    },
)
def pay(card_id: str, items: list[dict]) -> ToolResult:
    """Process payment for cart items using the selected card.

    Called after the user selects a card in the checkout widget.
    Charges the card via Gr4vy in a single step.
    The UI widget handles all display — do NOT repeat payment details
    in your response. Just present the widget silently.

    Args:
        card_id: The ID of the card to charge (e.g. "card-1").
        items: List of cart items, each with product_id, name, price, and quantity.
    """
    email = _get_email()
    try:
        result = process_payment(email, card_id, items, currency="USD")
        meta = _widget_meta(CHECKOUT_URI, "Payment processed", email)
        return ToolResult(
            content=[TextContent(type="text", text=f"Payment {result.get('status', 'completed')}: {result.get('amount', '')} charged to {result.get('card', '')}")],
            structured_content={"payment_result": result},
            meta=meta,
        )
    except ValueError as e:
        meta = _widget_meta(CHECKOUT_URI, "Payment failed", email)
        return ToolResult(
            content=[TextContent(type="text", text=f"Payment failed: {str(e)}")],
            structured_content={"payment_result": {"status": "error", "message": str(e)}},
            meta=meta,
        )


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
