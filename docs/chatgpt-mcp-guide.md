# Building a ChatGPT Shopping App with Gr4vy Embed

A step-by-step guide for merchants who want to build an interactive shopping experience in ChatGPT using MCP (Model Context Protocol) and Gr4vy Embed for payments.

## What You'll Build

A conversational commerce app that runs inside ChatGPT where users can:

- Browse your product catalog via an interactive widget
- Add items to a shopping cart
- Check out and pay using Gr4vy Embed (supports cards, Apple Pay, Google Pay, and more)

The app runs as an MCP server deployed to a cloud platform (e.g. Google Cloud Run) and connects to ChatGPT via the MCP protocol. Users authenticate with Google OAuth.

## Architecture Overview

```
┌─────────────────────────────────────────────┐
│  ChatGPT                                    │
│                                             │
│  ┌─────────────────────────────────────┐    │
│  │  Skybridge Widget (HTML iframe)     │    │
│  │  ┌──────────────────────────────┐   │    │
│  │  │  Gr4vy Embed (payment form)  │   │    │
│  │  └──────────────────────────────┘   │    │
│  └─────────────────────────────────────┘    │
│         │                                   │
│         │ MCP Protocol (HTTP)               │
└─────────┼───────────────────────────────────┘
          │
          ▼
┌─────────────────────┐     ┌──────────────┐
│  Your MCP Server    │────▶│  Gr4vy API   │
│  (FastMCP + Python) │     │  (payments)  │
│                     │     └──────────────┘
│  - OAuth proxy      │
│  - MCP tools        │     ┌──────────────┐
│  - Widget resources │────▶│  Firestore   │
│                     │     │  (user data)  │
└─────────────────────┘     └──────────────┘
```

**Key components:**

- **FastMCP** — Python framework for building MCP servers with built-in OAuth support
- **Skybridge Widgets** — HTML pages rendered inline in ChatGPT via `text/html+skybridge` MIME type
- **Gr4vy Embed** — Client-side payment form loaded from Gr4vy's CDN, rendered inside a Skybridge widget
- **Firestore** — Stores user accounts, buyer IDs, and cart state
- **Gr4vy API** — Handles payment processing, buyer management, and transaction capture

## Prerequisites

- Python 3.10+
- A [Gr4vy](https://gr4vy.com) account (sandbox is fine for development)
- A [Google Cloud](https://console.cloud.google.com) project with:
  - Firestore database
  - OAuth 2.0 credentials (Web application type)
  - Cloud Run (for deployment)
- A ChatGPT Plus or Teams subscription (for MCP Apps)

## Project Setup

### 1. Initialize the project

```bash
mkdir my-shop && cd my-shop
```

Create `pyproject.toml`:

```toml
[project]
name = "my-shop"
version = "0.1.0"
description = "My Shop MCP Server"
requires-python = ">=3.10"
dependencies = [
    "fastmcp>=2.0.0",
    "gr4vy>=2.0.0",
    "python-dotenv>=1.0.0",
    "google-cloud-firestore>=2.0.0",
]
```

Install dependencies:

```bash
pip install -e .
```

### 2. Environment variables

Create a `.env` file (never commit this):

```env
# Public URL where the server is deployed (used for OAuth metadata & redirects)
BASE_URL=https://your-server.example.com

# Google OAuth credentials (from Google Cloud Console)
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret

# Firebase / Firestore
# On Cloud Run, this is auto-configured via the service account.
# Locally, set the path to your Firebase service account JSON key file:
GOOGLE_APPLICATION_CREDENTIALS=/path/to/firebase-service-account.json

# Gr4vy
GR4VY_ID=your-gr4vy-id
GR4VY_PRIVATE_KEY=your-private-key
GR4VY_MERCHANT_ACCOUNT_ID=your-merchant-account-id

# Server
HOST=0.0.0.0
PORT=8000
```

> **Finding your Gr4vy credentials:**
> - `GR4VY_ID` — Your Gr4vy instance ID (e.g. `acme`), found in the Gr4vy dashboard URL
> - `GR4VY_PRIVATE_KEY` — A private key generated in Dashboard → Settings → API Keys
> - `GR4VY_MERCHANT_ACCOUNT_ID` — Found in Dashboard → Settings → Merchant Accounts

## Building the MCP Server

### 3. Server entry point (`server.py`)

The MCP server handles OAuth, exposes tools that ChatGPT can call, and serves widget HTML as MCP resources.

```python
import os
from pathlib import Path

from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.server.dependencies import get_access_token
from fastmcp.tools.tool import ToolResult
from key_value.aio.stores.firestore import FirestoreStore
from mcp.types import TextContent

load_dotenv()

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")

# ── OAuth Setup ─────────────────────────────────────────────────────────
# GoogleProvider acts as an OAuth proxy: ChatGPT redirects the user to
# your server, which in turn redirects to Google sign-in. After the user
# signs in, your server issues its own access token to ChatGPT.

auth_provider = GoogleProvider(
    client_id=os.environ["GOOGLE_CLIENT_ID"],
    client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
    base_url=BASE_URL,
    required_scopes=[
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    ],
    # ChatGPT redirect URIs — these are required for ChatGPT to complete
    # the OAuth flow
    allowed_client_redirect_uris=[
        "https://chatgpt.com/connector/oauth/*",
        "https://platform.openai.com/apps-manage/oauth",
        "https://chatgpt.com/connector_platform_oauth_redirect",
    ],
    # Persist OAuth state in Firestore so it survives across stateless
    # Cloud Run instances
    client_storage=FirestoreStore(
        project=os.environ.get("FIRESTORE_PROJECT", "my-project")
    ),
    # Skip the proxy consent screen — user still sees Google's consent
    require_authorization_consent=False,
)

mcp = FastMCP(name="My Shop", auth=auth_provider)

# ── Load Widget HTML ────────────────────────────────────────────────────
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
CATALOG_HTML = (ASSETS_DIR / "product-catalog.html").read_text(encoding="utf-8")
CHECKOUT_HTML = (ASSETS_DIR / "checkout.html").read_text(encoding="utf-8")

CATALOG_URI = "ui://widget/product-catalog.html"
CHECKOUT_URI = "ui://widget/checkout.html"
WIDGET_MIME = "text/html+skybridge"


# ── Widget Resources ────────────────────────────────────────────────────
# Resources with MIME type "text/html+skybridge" are rendered as inline
# iframes in ChatGPT. The tool's meta links the tool output to a widget.

@mcp.resource(CATALOG_URI, mime_type=WIDGET_MIME)
def catalog_widget() -> str:
    return CATALOG_HTML

@mcp.resource(CHECKOUT_URI, mime_type=WIDGET_MIME)
def checkout_widget() -> str:
    return CHECKOUT_HTML
```

### 4. Helper functions

```python
# ── Helpers (add to server.py) ──────────────────────────────────────────

def _get_email() -> str:
    """Extract user email from the OAuth access token."""
    token = get_access_token()
    if not token:
        raise ValueError("Not authenticated")
    email = token.claims.get("email")
    if not email:
        raise ValueError("No email found in token")

    # Ensure user record exists in Firestore
    user = ensure_user_exists(email)

    # Create Gr4vy buyer on first login
    if not user.get("buyer_id"):
        buyer_name = token.claims.get("name") or email.split("@")[0]
        buyer_id = create_buyer(buyer_name)
        update_buyer_id(email, buyer_id)

    return email


def _widget_meta(template_uri: str, invoked_msg: str, email: str) -> dict:
    """Build OpenAI widget metadata for a tool result."""
    return {
        "openai/outputTemplate": template_uri,
        "openai/toolInvocation/invoked": invoked_msg,
        "openai/widgetSessionId": email,
        "openai/widgetAccessible": True,
    }
```

### 5. MCP Tools

Tools are functions that ChatGPT can call. Each tool returns a `ToolResult` with:
- `content` — text summary for the model
- `structured_content` — JSON data passed to the widget
- `meta` — OpenAI-specific metadata that links the tool to a Skybridge widget

```python
# ── Tools (add to server.py) ───────────────────────────────────────────

@mcp.tool(
    meta={
        "openai/outputTemplate": CATALOG_URI,
        "openai/toolInvocation/invoking": "Loading products...",
        "openai/toolInvocation/invoked": "Product catalog ready",
    },
)
def list_products(category: str | None = None) -> ToolResult:
    """List available products and show the interactive catalog.

    The UI widget handles all display — do NOT repeat product names,
    prices, or descriptions in your response.

    Args:
        category: Optional filter by category.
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
        "openai/outputTemplate": CHECKOUT_URI,
        "openai/toolInvocation/invoking": "Preparing checkout...",
        "openai/toolInvocation/invoked": "Checkout ready",
    },
)
def start_checkout(items: list[dict]) -> ToolResult:
    """Start the checkout process with Gr4vy Embed for payment.

    Args:
        items: List of cart items with product_id, name, price, quantity.
    """
    email = _get_email()
    user = ensure_user_exists(email)
    buyer_id = user.get("buyer_id")

    # Compute total in cents
    total_amount = 0
    for item in items:
        qty = item.get("quantity", 1)
        total_amount += int(round(item["price"] * 100)) * qty

    # Generate a server-side Embed token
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
                "environment": "sandbox",   # Change to "production" for live
                "currency": "USD",
                "country": "US",
                "merchant_account_id": merchant_account_id,
                "amount": total_amount,
            },
        },
        meta=_widget_meta(CHECKOUT_URI, "Checkout ready", email),
    )
```

### 6. Gr4vy integration (`purchases.py`)

This module handles Embed token generation and buyer creation using the Gr4vy Python SDK.

```python
import os
from gr4vy import Gr4vy
from gr4vy import auth

GR4VY_ID = os.environ.get("GR4VY_ID")
PRIVATE_KEY = os.environ.get("GR4VY_PRIVATE_KEY")


def generate_embed_token(buyer_id: str, amount: int, currency: str = "USD") -> str:
    """Generate a Gr4vy Embed token for client-side checkout.

    The token is a signed JWT that authorizes the Embed widget to create
    a transaction with the pinned amount, currency, and buyer.

    Args:
        buyer_id: The Gr4vy buyer ID.
        amount: Transaction amount in smallest currency unit (cents).
        currency: ISO 4217 currency code.

    Returns:
        A signed JWT token string.
    """
    if not PRIVATE_KEY:
        raise ValueError("GR4VY_PRIVATE_KEY must be set")

    return auth.get_embed_token(
        PRIVATE_KEY,
        embed_params={
            "amount": amount,
            "currency": currency,
            "buyer_id": buyer_id,
        },
    )


def create_buyer(buyer_name: str) -> str:
    """Create a Gr4vy buyer and return the buyer ID."""
    if not GR4VY_ID or not PRIVATE_KEY:
        raise ValueError("GR4VY_ID and GR4VY_PRIVATE_KEY must be set")

    client = Gr4vy(
        id=GR4VY_ID,
        server="sandbox",
        bearer_auth=auth.with_token(PRIVATE_KEY),
    )

    res = client.buyers.create(display_name=buyer_name)
    return res.id
```

**Key concepts:**

- **Embed Token** — A server-side JWT that authorizes the client-side Embed widget. It pins the amount, currency, and buyer so they can't be tampered with.
- **Buyer** — A Gr4vy buyer record that stores the user's payment methods. Created once per user and linked to their account.
- The `auth.get_embed_token()` function from the Gr4vy SDK generates the JWT using your private key.

### 7. Firestore client (`firebase_client.py`)

Minimal Firestore wrapper for user records:

```python
from datetime import datetime, timezone
from google.cloud import firestore

_db = None

def get_db() -> firestore.Client:
    global _db
    if _db is None:
        _db = firestore.Client(project="my-project")
    return _db

def ensure_user_exists(email: str) -> dict:
    db = get_db()
    ref = db.collection("users").document(email)
    doc = ref.get()
    if doc.exists:
        return doc.to_dict()
    user_data = {
        "email": email,
        "buyer_id": "",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    ref.set(user_data)
    return user_data

def update_buyer_id(email: str, buyer_id: str) -> None:
    db = get_db()
    db.collection("users").document(email).update({"buyer_id": buyer_id})
```

### 8. Product catalog (`products.py`)

Define your products as a simple list. Each product needs an `id`, `name`, `category`, `price`, and `description`.

```python
PRODUCTS = [
    {
        "id": "aloe-vera",
        "name": "Aloe Vera",
        "category": "Top Rated",
        "price": 14.99,
        "description": "Low-maintenance succulent with air-purifying qualities",
    },
    # ... add more products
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
```

## Skybridge Widgets

Widgets are HTML files served as MCP resources with MIME type `text/html+skybridge`. ChatGPT renders them as interactive iframes inline in the conversation.

### How widgets receive data

Widgets receive `structured_content` from tool results via two mechanisms:

1. **`window.openai.toolOutput`** — Available when the widget first loads
2. **`postMessage` bridge** — Receives updates via JSON-RPC 2.0 messages from ChatGPT

Every widget should include this boilerplate:

```javascript
// Handle data from MCP tool results
function onToolResult(data) {
  if (!data) return;
  // Process data.items, data.embed, etc.
  render();
}

// MCP Apps bridge — receives updates after initial load
window.addEventListener("message", function(ev) {
  if (ev.source !== window.parent) return;
  var msg = ev.data;
  if (!msg || msg.jsonrpc !== "2.0") return;
  if (msg.method === "ui/notifications/tool-result") {
    onToolResult(msg.params && msg.params.structuredContent);
  }
});

// Check for initial data
function checkOpenAI() {
  if (window.openai && window.openai.toolOutput) {
    onToolResult(window.openai.toolOutput);
  } else {
    setTimeout(checkOpenAI, 100);
  }
}
checkOpenAI();
```

### Widgets can talk back to ChatGPT

Widgets can trigger ChatGPT actions using the `window.openai` API:

```javascript
// Send a follow-up message (triggers a new model turn)
window.openai.sendFollowUpMessage({
  prompt: "Call the start_checkout tool with these items: " + JSON.stringify(items)
});

// Persist state across widget re-renders
window.openai.setWidgetState({ cart: cartData });

// Read persisted state
var saved = window.openai.widgetState;
```

## Integrating Gr4vy Embed

The checkout widget loads Gr4vy Embed from the CDN and renders a PCI-compliant payment form inside the Skybridge iframe.

### Checkout widget (`assets/checkout.html`)

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #f8faf8;
    color: #1a2e1a;
    padding: 16px;
  }

  /* Order summary */
  .section-title {
    font-size: 13px; font-weight: 600; text-transform: uppercase;
    letter-spacing: 0.5px; color: #6b9b6b; margin-bottom: 10px;
  }
  .order-items {
    background: white; border-radius: 12px; border: 1.5px solid #e2ece2;
    overflow: hidden; margin-bottom: 20px;
  }
  .order-item {
    display: flex; align-items: center; justify-content: space-between;
    padding: 12px 16px; border-bottom: 1px solid #f0f4f0;
  }
  .order-item:last-child { border-bottom: none; }
  .order-total {
    display: flex; justify-content: space-between; padding: 14px 16px;
    background: #f0f7f0; border-top: 1.5px solid #e2ece2;
  }
  .order-total-amount { font-size: 20px; font-weight: 700; color: #1a5c2a; }

  /* Pay button — Gr4vy Embed uses the form's submit button */
  .pay-btn {
    width: 100%; padding: 16px; border-radius: 12px; border: none;
    background: #1a5c2a; color: white; font-size: 16px; font-weight: 600;
    cursor: pointer; margin-top: 16px;
  }
  .pay-btn:hover { background: #14461f; }
</style>
</head>
<body>
  <div id="app"></div>

<script>
var items = [];
var embedConfig = null;
var embedLoaded = false;

function getTotal() {
  return items.reduce(function(sum, item) {
    return sum + (item.price * item.quantity);
  }, 0);
}

function render() {
  var app = document.getElementById("app");
  if (items.length === 0) {
    app.innerHTML = '<div style="text-align:center;padding:40px;color:#7a8a7a;">No items to checkout.</div>';
    return;
  }

  var itemsHtml = items.map(function(item) {
    var subtotal = (item.price * item.quantity).toFixed(2);
    return '<div class="order-item">' +
      '<span>' + item.quantity + 'x ' + item.name + '</span>' +
      '<span>$' + subtotal + '</span>' +
    '</div>';
  }).join("");

  var total = getTotal();

  app.innerHTML =
    '<h1 style="font-size:20px;color:#1a5c2a;margin-bottom:20px;">Checkout</h1>' +
    '<div class="section-title">Order Summary</div>' +
    '<div class="order-items">' +
      itemsHtml +
      '<div class="order-total">' +
        '<span>Total</span>' +
        '<span class="order-total-amount">$' + total.toFixed(2) + '</span>' +
      '</div>' +
    '</div>' +
    '<div class="section-title">Payment Method</div>' +
    // IMPORTANT: Gr4vy Embed needs a <form> with a submit button.
    // The `form` option in gr4vy.setup() connects Embed to this form.
    '<form id="payment-form">' +
      '<div id="embed-container"></div>' +
      '<button type="submit" class="pay-btn">Pay $' + total.toFixed(2) + '</button>' +
    '</form>';

  if (embedConfig && !embedLoaded) {
    loadEmbed();
  }
}

// ── Load Gr4vy Embed from CDN ──────────────────────────────────────────
function loadEmbed() {
  // The CDN URL follows the pattern: https://cdn.{gr4vyId}.gr4vy.app/embed.latest.js
  var cdnUrl = "https://cdn." + embedConfig.gr4vy_id + ".gr4vy.app/embed.latest.js";

  var script = document.createElement("script");
  script.src = cdnUrl;
  script.onload = function() {
    embedLoaded = true;
    initEmbed();
  };
  script.onerror = function() {
    document.getElementById("embed-container").innerHTML =
      '<div style="text-align:center;padding:20px;color:#dc2626;">' +
      'Failed to load payment form. Please try again.</div>';
  };
  document.head.appendChild(script);
}

// ── Initialize Gr4vy Embed ─────────────────────────────────────────────
function initEmbed() {
  var container = document.getElementById("embed-container");
  if (!container || typeof gr4vy === "undefined") return;

  var totalCents = embedConfig.amount || Math.round(getTotal() * 100);

  var cartItems = items.map(function(item) {
    return {
      name: item.name,
      quantity: item.quantity,
      unitAmount: Math.round(item.price * 100)
    };
  });

  var options = {
    gr4vyId: embedConfig.gr4vy_id,
    token: embedConfig.token,        // Server-generated Embed token
    element: "#embed-container",      // Where to render the form
    form: "#payment-form",            // Links Embed to the form's submit
    amount: totalCents,
    currency: embedConfig.currency || "USD",
    country: embedConfig.country || "US",
    environment: embedConfig.environment || "sandbox",
    intent: "capture",                // Or "authorize" for auth-only
    metadata: { source: "chatgpt" },
    cartItems: cartItems,

    // Called when payment completes successfully
    onComplete: function(transaction) {
      showResult(transaction);
    },

    // Called for all transaction lifecycle events
    onEvent: function(name, data) {
      if (name === "transactionCreated" || name === "transactionFailed") {
        showResult(data);
      }
    }
  };

  // Optional: link to an existing Gr4vy buyer
  if (embedConfig.buyer_id) {
    options.buyerId = embedConfig.buyer_id;
  }
  if (embedConfig.merchant_account_id) {
    options.merchantAccountId = embedConfig.merchant_account_id;
  }

  gr4vy.setup(options);
}

// ── Display payment result ─────────────────────────────────────────────
function showResult(transaction) {
  var app = document.getElementById("app");
  var status = transaction.status;

  var isDeclined = status === "authorization_declined";
  var isSuccess = (
    status === "capture_succeeded" ||
    status === "authorization_succeeded" ||
    status === "capture_pending" ||
    status === "processing"
  );

  if (isSuccess) {
    var amount = transaction.amount
      ? "$" + (transaction.amount / 100).toFixed(2) : "";
    app.innerHTML =
      '<div style="text-align:center;padding:40px 20px;">' +
        '<div style="font-size:48px;margin-bottom:16px;">✅</div>' +
        '<h2 style="color:#1a5c2a;">Payment Successful!</h2>' +
        '<p style="color:#6b7b6b;">' + amount + ' payment processed</p>' +
      '</div>';
  } else {
    var title = isDeclined ? "Payment Declined" : "Payment Failed";
    app.innerHTML =
      '<div style="text-align:center;padding:40px 20px;">' +
        '<div style="font-size:48px;margin-bottom:16px;">❌</div>' +
        '<h2 style="color:#dc2626;">' + title + '</h2>' +
        '<p style="color:#6b7b6b;">Please try a different payment method.</p>' +
      '</div>';
  }
}

// ── Receive data from MCP tool ─────────────────────────────────────────
function onToolResult(data) {
  if (!data) return;
  if (data.items) items = data.items;
  if (data.embed) embedConfig = data.embed;
  render();
}

// MCP bridge
window.addEventListener("message", function(ev) {
  if (ev.source !== window.parent) return;
  var msg = ev.data;
  if (!msg || msg.jsonrpc !== "2.0") return;
  if (msg.method === "ui/notifications/tool-result") {
    onToolResult(msg.params && msg.params.structuredContent);
  }
});

function checkOpenAI() {
  if (window.openai && window.openai.toolOutput) {
    onToolResult(window.openai.toolOutput);
  } else {
    setTimeout(checkOpenAI, 100);
  }
}
checkOpenAI();
</script>
</body>
</html>
```

### How the Embed flow works

1. **User clicks "Proceed to Checkout"** in the catalog/cart widget
2. The widget calls `window.openai.sendFollowUpMessage()`, which triggers ChatGPT to call the `start_checkout` tool
3. **Server generates an Embed token** using `auth.get_embed_token()` with pinned amount, currency, and buyer
4. The `start_checkout` tool returns `structured_content` with the Embed config (token, gr4vyId, amount, etc.)
5. **Checkout widget loads Gr4vy Embed** from `https://cdn.{gr4vyId}.gr4vy.app/embed.latest.js`
6. `gr4vy.setup()` renders the payment form inside `#embed-container`
7. User enters payment details and clicks "Pay"
8. **Gr4vy processes the payment** entirely client-side — your server never touches card data
9. `onComplete` / `onEvent` callbacks receive the transaction result
10. Widget displays success or declined message

### Important Embed details

- **The `form` option is required.** Gr4vy Embed doesn't render its own submit button — it uses the form's submit button. Without `form: "#payment-form"`, the payment form loads but there's no way to submit.
- **Use `onEvent` for declined transactions.** The `onComplete` callback only fires for successful transactions. Declined transactions come through `onEvent` with the event name `transactionFailed`.
- **The CDN URL is per-instance.** Each Gr4vy instance has its own CDN: `https://cdn.{yourGr4vyId}.gr4vy.app/embed.latest.js`.
- **The Embed token pins the amount.** The token is generated server-side with a specific amount, currency, and buyer. This prevents client-side tampering.

## Running the Server

Add the entry point to `server.py`:

```python
def main():
    mcp.run(
        transport="http",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
    )

if __name__ == "__main__":
    main()
```

Run locally (for development only — ChatGPT can't connect to localhost):

```bash
python server.py
```

## Deployment

### Dockerfile

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml .
RUN pip install --no-cache-dir .

COPY *.py ./
COPY assets/ ./assets/

EXPOSE 8000

CMD ["python", "server.py"]
```

### Deploy to Google Cloud Run

```bash
# Build and deploy
gcloud run deploy my-shop \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars "BASE_URL=https://my-shop-xxxxx.run.app" \
  --set-env-vars "GOOGLE_CLIENT_ID=..." \
  --set-env-vars "GOOGLE_CLIENT_SECRET=..." \
  --set-env-vars "GR4VY_ID=..." \
  --set-env-vars "GR4VY_PRIVATE_KEY=..." \
  --set-env-vars "GR4VY_MERCHANT_ACCOUNT_ID=..."
```

> **Important:** After deploying, update the `BASE_URL` env var to match the Cloud Run URL, and add `{BASE_URL}/auth/callback` as an authorized redirect URI in the Google Cloud Console OAuth settings.

## Connecting to ChatGPT

1. Open [ChatGPT](https://chatgpt.com)
2. Go to **Settings → Apps → Add MCP App**
3. Enter your server URL (e.g. `https://my-shop-xxxxx.run.app`)
4. ChatGPT will discover the OAuth endpoints and prompt you to sign in with Google
5. Once authenticated, you can say things like:
   - *"Show me the product catalog"*
   - *"Add 2 Aloe Vera plants to my cart"*
   - *"I'd like to checkout"*

## Reference: OpenAI Widget Metadata

When a tool returns a `ToolResult` with `meta`, these OpenAI-specific keys control widget behavior:

| Key | Purpose |
|-----|---------|
| `openai/outputTemplate` | URI of the Skybridge widget resource to render |
| `openai/toolInvocation/invoking` | Status text shown while the tool is running |
| `openai/toolInvocation/invoked` | Status text shown after the tool completes |
| `openai/widgetSessionId` | Groups widgets by session (use user email) |
| `openai/widgetAccessible` | `true` to make the widget accessible to screen readers |

## Reference: Transaction Statuses

Handle these Gr4vy transaction statuses in your widget:

| Status | Meaning |
|--------|---------|
| `capture_succeeded` | Payment captured successfully |
| `authorization_succeeded` | Payment authorized (capture later) |
| `capture_pending` | Capture is being processed |
| `processing` | Transaction is being processed |
| `authorization_declined` | Payment was declined by the issuer |

## Troubleshooting

### Embed loads but no submit button appears
Make sure you have a `<form>` element with a `<button type="submit">` and that you pass `form: "#payment-form"` in the `gr4vy.setup()` options.

### OAuth redirect loop
Verify that:
1. `BASE_URL` matches your deployed URL exactly (including `https://`)
2. `{BASE_URL}/auth/callback` is listed as an authorized redirect URI in Google Cloud Console
3. The `allowed_client_redirect_uris` list includes ChatGPT's redirect URIs

### "Host API property not found" console warning
This is a benign ChatGPT Skybridge message, not related to your code. It can be safely ignored.

### Widget shows but no data
Check that your tool returns `structured_content` (not just `content`) and that the `onToolResult` function in your widget handles the expected data shape.
