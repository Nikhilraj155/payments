# Payment Service — API Reference

Complete API documentation for the Payment Service. This service acts as a payment middleware between your application and payment providers (Razorpay, Stripe, Paytm).

---

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Authentication](#authentication)
- [Base URL](#base-url)
- [Webhook Setup (Both Directions)](#webhook-setup-both-directions)
- [API Endpoints](#api-endpoints)
  - [Health Checks](#health-checks)
  - [Providers](#providers)
  - [Tenants](#tenants)
  - [Provider Configuration](#provider-configuration)
  - [API Keys](#api-keys)
  - [Payments](#payments)
  - [Payment Verification](#payment-verification)
  - [Payment Cancellation](#payment-cancellation)
  - [Refunds](#refunds)
  - [Webhooks (from providers)](#webhooks-from-providers)
- [Webhook Delivery (to your service)](#webhook-delivery-to-your-service)
- [Integration Guide](#integration-guide)
  - [Quick Start](#quick-start)
  - [Frontend Checkout Flows](#frontend-checkout-flows)
  - [Backend Integration Examples](#backend-integration-examples)
- [Payment Status Flow](#payment-status-flow)
- [Error Handling](#error-handling)
- [Rate Limits](#rate-limits)
- [Environment Variables](#environment-variables)

---

## Architecture Overview

```
┌─────────────────────┐         ┌─────────────────────────┐         ┌──────────────────┐
│   Your Application  │         │    Payment Service       │         │ Payment Provider │
│   (Client Service)  │         │    (this service)        │         │ Razorpay/Stripe/ │
│                     │         │                          │         │ Paytm            │
│  ┌───────────┐      │  HTTP   │                          │  HTTP   │                  │
│  │ Backend   │──────┼────────>│  POST /v1/payments       │────────>│  Create Order    │
│  │           │<─────┼─────────│  (checkout_url returned)  │<────────│                  │
│  └───────────┘      │         │                          │         │                  │
│                     │         │                          │         │                  │
│  ┌───────────┐      │         │                          │         │                  │
│  │ Frontend  │──────┼─────────┼──────────────────────────┼────────>│  Customer Pays   │
│  │           │<─────┼─────────┼──────────────────────────┼─────────│  (redirect back) │
│  └───────────┘      │         │                          │         │                  │
│                     │         │                          │         │                  │
│  ┌───────────┐      │         │  POST /v1/webhooks/      │         │                  │
│  │ Webhook   │<─────┼─────────│  {tenant}/{provider}     │<────────│  Webhook Event   │
│  │ Endpoint  │      │  POST   │  (forwards to your URL)  │         │                  │
│  └───────────┘      │         └─────────────────────────┘         └──────────────────┘
└─────────────────────┘
```

**Two webhook directions:**
1. **Provider → Payment Service**: Provider sends payment events to `/v1/webhooks/{tenant_id}/{provider}`
2. **Payment Service → Your Service**: Payment Service forwards payment status to your `webhook_url`

---

## Authentication

All API calls (except tenant creation and webhook endpoints) require a Bearer token:

```http
Authorization: Bearer sk_test_my-merchant_xxxxx
```

**API Key format:** `sk_{environment}_{tenant_slug}_{random}`

- `environment`: `test` or `live`
- Key is shown only once when created — store it securely
- Keys are stored as SHA-256 hashes (not reversible)

**No authentication required for:**
- `POST /v1/tenants` (creates tenant + returns first API key)
- `POST /v1/webhooks/{tenant_id}/{provider}` (verified by provider signature)
- Health check endpoints

---

## Base URL

| Environment | URL |
|---|---|
| Local | `http://localhost:8000` |
| Production | Your deployed URL (set as `WEBHOOK_BASE_URL` env var) |

---

## Webhook Setup (Both Directions)

### Direction 1: Provider → Payment Service

Configure your payment provider's webhook URL to point to this service:

```
https://<your-payment-service-domain>/v1/webhooks/{tenant_id}/{provider}
```

**Examples:**
| Provider | Webhook URL |
|---|---|
| Razorpay | `https://payments.yourcompany.com/v1/webhooks/abc-123/razorpay` |
| Stripe | `https://payments.yourcompany.com/v1/webhooks/abc-123/stripe` |
| Paytm | `https://payments.yourcompany.com/v1/webhooks/abc-123/paytm` |

**Where to configure:**
- **Razorpay**: Dashboard → Settings → Webhooks → Add New Webhook
- **Stripe**: Dashboard → Developers → Webhooks → Add Endpoint
- **Paytm**: Dashboard → Developer Settings → Webhooks

The webhook secret you set in the provider dashboard must match the `webhook_secret` in your provider credentials (Step 6 in [Quick Start](#quick-start)).

### Direction 2: Payment Service → Your Service

When creating a payment, pass your service's callback URL in the `webhook_url` field:

```json
{
  "amount": 50000,
  "provider": "razorpay",
  "return_url": "https://yourapp.com/checkout/complete",
  "webhook_url": "https://yourapp.com/api/webhooks/payment-status"
}
```

When the payment reaches `COMPLETED` status (both API verification and provider webhook verified), this service will POST to your `webhook_url`:

```json
{
  "payment_id": "pay-uuid-123",
  "status": "COMPLETED",
  "provider": "razorpay",
  "provider_ref": "order_xxxxx",
  "amount": 50000,
  "currency": "INR"
}
```

**Retry policy:** 5 attempts with exponential backoff — 1min, 5min, 15min, 30min, 1hr.

**Requirements for your webhook endpoint:**
- Must be a publicly accessible HTTPS URL (no localhost, no private IPs)
- Must return 2xx status code to acknowledge receipt
- Non-2xx response triggers retry

---

## API Endpoints

### Health Checks

#### `GET /health`
Basic health check.

#### `GET /health/live`
Liveness probe for Kubernetes/container orchestration.

#### `GET /health/ready`
Readiness probe — checks database and Redis connectivity.

#### `GET /health/providers`
Returns circuit breaker status for each payment provider.

---

### Providers

#### `GET /v1/providers`

Lists all supported payment providers with their configuration requirements. **No authentication required.**

**Response** `200`:
```json
{
  "providers": [
    {
      "name": "razorpay",
      "display_name": "Razorpay",
      "description": "Indian payment gateway supporting cards, UPI, netbanking, and wallets",
      "supported_currencies": ["INR"],
      "credentials_required": ["key_id", "key_secret", "webhook_secret"],
      "checkout_type": "sdk"
    },
    {
      "name": "stripe",
      "display_name": "Stripe",
      "description": "Global payment processor supporting cards and bank transfers",
      "supported_currencies": ["INR", "USD", "EUR", "GBP"],
      "credentials_required": ["secret_key", "webhook_secret"],
      "checkout_type": "redirect"
    }
  ],
  "count": 2
}
```

| Field | Description |
|---|---|
| `name` | Provider identifier to use in API calls |
| `credentials_required` | Fields needed when configuring provider via `POST /v1/tenants/{id}/providers` |
| `checkout_type` | `sdk` = use provider's JS SDK with `checkout_data`, `redirect` = redirect to `checkout_url` |

---

### Tenants

#### `POST /v1/tenants`

Creates a new tenant and returns the first API key automatically. **No authentication required.**

**Request:**
```json
{
  "name": "My Company",
  "slug": "my-company"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | Yes | Display name |
| `slug` | string | Yes | URL-safe identifier (`^[a-z0-9-]+$`) |

**Response** `201`:
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "My Company",
  "slug": "my-company",
  "is_active": true,
  "created_at": "2026-04-15T10:00:00Z",
  "api_key": "sk_test_my-company_a1b2c3d4e5f6",
  "api_key_id": "key-uuid",
  "api_key_prefix": "sk_test_my-c..."
}
```

> **Save the `api_key`** — it is shown only once.

---

### Provider Configuration

#### `POST /v1/tenants/{tenant_id}/providers`

Adds payment provider credentials for a tenant. Credentials are encrypted at rest (AES-256-GCM).

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
```

**Razorpay:**
```json
{
  "provider": "razorpay",
  "credentials": {
    "key_id": "rzp_test_xxxxx",
    "key_secret": "your_key_secret",
    "webhook_secret": "your_webhook_secret"
  },
  "is_default": true
}
```

**Stripe:**
```json
{
  "provider": "stripe",
  "credentials": {
    "secret_key": "sk_test_xxxxx",
    "webhook_secret": "whsec_xxxxx"
  },
  "is_default": true
}
```

**Paytm:**
```json
{
  "provider": "paytm",
  "credentials": {
    "merchant_id": "your_mid",
    "merchant_key": "your_key",
    "webhook_secret": "your_webhook_secret"
  },
  "is_default": true
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `provider` | string | Yes | `razorpay`, `stripe`, or `paytm` |
| `credentials` | object | Yes | Provider-specific credentials (see above) |
| `is_default` | boolean | No | Set as default provider for this tenant |

---

### API Keys

#### `POST /v1/tenants/{tenant_id}/api-keys`

Creates an additional API key for a tenant. The first key is auto-created with the tenant.

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
```

**Request:**
```json
{
  "name": "Production Key",
  "environment": "live",
  "scopes": ["payments:write", "payments:read", "refunds:write", "refunds:read"],
  "expires_at": null
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | Yes | Key name for identification |
| `environment` | string | Yes | `test` or `live` |
| `scopes` | string[] | Yes | `payments:write`, `payments:read`, `refunds:write`, `refunds:read` |
| `expires_at` | datetime | No | Expiry time, `null` for no expiry |

**Response** `201`:
```json
{
  "id": "key-uuid",
  "key_prefix": "sk_live_my-c...",
  "name": "Production Key",
  "environment": "live",
  "scopes": ["payments:write", "payments:read", "refunds:write", "refunds:read"],
  "is_active": true,
  "created_at": "2026-04-15T10:00:00Z",
  "key": "sk_live_my-company_x1y2z3"
}
```

> **Save the `key`** — it is shown only once.

---

### Payments

#### `POST /v1/payments`

Creates a new payment order with the specified provider.

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
Content-Type: application/json
Idempotency-Key: order-1001
```

**Request:**
```json
{
  "amount": 50000,
  "currency": "INR",
  "provider": "razorpay",
  "customer": {
    "email": "user@example.com",
    "phone": "9876543210"
  },
  "metadata": {
    "order_id": "order-1001",
    "merchant_name": "My Store"
  },
  "return_url": "https://myapp.com/checkout/complete",
  "webhook_url": "https://myapp.com/api/webhooks/payment-status"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `amount` | integer | Yes | Amount in smallest unit (paise for INR). Min: 1, Max: 10,000,000,00 |
| `currency` | string | No | 3-letter currency code. Default: `INR` |
| `provider` | string | No | `razorpay`, `stripe`, or `paytm`. Uses tenant's default if omitted |
| `customer` | object | No | `{ "email": "...", "phone": "..." }` |
| `metadata` | object | No | Any key-value pairs stored with the payment |
| `return_url` | string | Yes | Where to redirect the customer after checkout |
| `webhook_url` | string | No | **Your service's URL** to receive payment status updates |

**Response** `201`:
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "PENDING",
  "amount": 50000,
  "currency": "INR",
  "provider": "razorpay",
  "provider_ref": "order_ABCDEF123",
  "checkout_url": "https://api.razorpay.com/v1/checkout/...",
  "checkout_data": {
    "provider": "razorpay",
    "key": "rzp_test_xxxxx",
    "order_id": "order_ABCDEF123",
    "amount": 50000,
    "currency": "INR",
    "callback_url": "https://myapp.com/checkout/complete",
    "prefill": {
      "email": "user@example.com",
      "contact": "9876543210"
    },
    "notes": {
      "order_id": "order-1001"
    }
  },
  "return_url": "https://myapp.com/checkout/complete",
  "created_at": "2026-04-15T10:00:00Z"
}
```

#### `GET /v1/payments/{payment_id}`

Retrieves payment details.

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
```

**Response** `200`:
```json
{
  "id": "payment-uuid",
  "status": "COMPLETED",
  "amount": 50000,
  "currency": "INR",
  "provider": "razorpay",
  "provider_ref": "order_ABCDEF123",
  "payment_method": "card",
  "customer_email": "user@example.com",
  "customer_phone": "9876543210",
  "metadata": { "order_id": "order-1001" },
  "api_verified": true,
  "webhook_verified": true,
  "total_refunded": 0,
  "created_at": "2026-04-15T10:00:00Z",
  "completed_at": "2026-04-15T10:01:00Z",
  "updated_at": "2026-04-15T10:01:00Z"
}
```

---

### Payment Verification

#### `POST /v1/payments/{payment_id}/verify`

Verifies payment after customer completes checkout. This is the API-side of double verification.

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
```

**Request (Razorpay):**
```json
{
  "provider_data": {
    "razorpay_payment_id": "pay_xxxxx",
    "razorpay_order_id": "order_xxxxx",
    "razorpay_signature": "signature_xxxxx"
  }
}
```

**Request (Stripe):**
```json
{
  "provider_data": {
    "session_id": "cs_xxxxx"
  }
}
```

**Response** `200`:
```json
{
  "id": "payment-uuid",
  "status": "PROCESSING",
  "amount": 50000,
  "provider": "razorpay",
  "api_verified": true,
  "webhook_verified": false
}
```

> Status will be `PROCESSING` until webhook also verifies. Then it becomes `COMPLETED`.

---

### Payment Cancellation

#### `POST /v1/payments/{payment_id}/cancel`

Cancels a pending payment or triggers refund for a completed payment.

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
```

**Request:**
```json
{
  "reason": "Customer cancelled checkout",
  "refund_if_paid": false
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | No | Reason for cancellation (max 255 chars) |
| `refund_if_paid` | boolean | No | If `true` and payment is COMPLETED, triggers a full refund |

---

### Refunds

#### `POST /v1/payments/{payment_id}/refunds`

Creates a refund for a completed payment. Supports full and partial refunds.

**Headers:**
```http
Authorization: Bearer sk_test_my-company_xxxxx
Idempotency-Key: refund-order-1001
```

**Request:**
```json
{
  "amount": 25000,
  "reason": "Partial refund for returned item"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `amount` | integer | No | Refund amount in smallest unit. Omit for full refund |
| `reason` | string | No | Reason for refund |

**Response** `201`:
```json
{
  "id": "refund-uuid",
  "payment_id": "payment-uuid",
  "amount": 25000,
  "status": "pending",
  "provider_ref": "rfnd_xxxxx",
  "failure_reason": null,
  "created_at": "2026-04-15T10:05:00Z",
  "updated_at": "2026-04-15T10:05:00Z"
}
```

---

### Webhooks (from providers)

#### `POST /v1/webhooks/{tenant_id}/{provider}`

Receives webhook events from payment providers. **No API key required** — verified by provider signature.

**Required Headers (per provider):**
| Provider | Header |
|---|---|
| Razorpay | `x-razorpay-signature` |
| Stripe | `stripe-signature` |
| Paytm | `x-paytm-checksum` |

**Response** `200`:
```json
{
  "status": "processed",
  "event_id": "evt_xxxxx",
  "payment_id": "payment-uuid"
}
```

---

## Webhook Delivery (to your service)

When a payment reaches `COMPLETED` status and has a `webhook_url`, the service delivers a POST request to your URL.

### Payload your service receives

```json
{
  "payment_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "COMPLETED",
  "provider": "razorpay",
  "provider_ref": "order_ABCDEF123",
  "amount": 50000,
  "currency": "INR"
}
```

### Your endpoint requirements

- Must return HTTP `2xx` to acknowledge
- Must be publicly accessible (no `localhost`, no private IPs)
- Must use `http` or `https` scheme

### Retry schedule

| Attempt | Delay |
|---|---|
| 1 | Immediate |
| 2 | 1 minute |
| 3 | 5 minutes |
| 4 | 15 minutes |
| 5 | 30 minutes |

After 5 failed attempts, delivery is marked `EXHAUSTED`.

### Example: receiving webhook in Express.js

```javascript
app.post('/api/webhooks/payment-status', (req, res) => {
  const { payment_id, status, provider, amount, currency } = req.body;

  if (status === 'COMPLETED') {
    // Update your order as paid
    await Order.update({ payment_status: 'paid' }, { where: { payment_id } });
  }

  res.status(200).json({ received: true });
});
```

### Example: receiving webhook in FastAPI

```python
@app.post("/api/webhooks/payment-status")
async def payment_webhook(payload: dict):
    if payload["status"] == "COMPLETED":
        # Update your order as paid
        await update_order(payload["payment_id"], status="paid")
    return {"received": True}
```

### Example: receiving webhook in Django

```python
@csrf_exempt
def payment_webhook(request):
    payload = json.loads(request.body)
    if payload["status"] == "COMPLETED":
        Order.objects.filter(payment_id=payload["payment_id"]).update(status="paid")
    return JsonResponse({"received": True})
```

---

## Integration Guide

### Quick Start

```bash
# Step 1: Create tenant (returns API key)
curl -X POST http://localhost:8000/v1/tenants \
  -H "Content-Type: application/json" \
  -d '{"name": "My Store", "slug": "my-store"}'

# Step 2: Configure provider (use the api_key from Step 1)
curl -X POST http://localhost:8000/v1/tenants/{tenant_id}/providers \
  -H "Authorization: Bearer sk_test_my-store_xxxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "razorpay",
    "credentials": {
      "key_id": "rzp_test_xxxxx",
      "key_secret": "secret",
      "webhook_secret": "webhook_secret"
    },
    "is_default": true
  }'

# Step 3: Configure provider webhook URL in Razorpay dashboard:
#   https://your-domain.com/v1/webhooks/{tenant_id}/razorpay

# Step 4: Create a payment
curl -X POST http://localhost:8000/v1/payments \
  -H "Authorization: Bearer sk_test_my-store_xxxxx" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: order-001" \
  -d '{
    "amount": 50000,
    "currency": "INR",
    "provider": "razorpay",
    "customer": {"email": "user@example.com"},
    "return_url": "https://myapp.com/done",
    "webhook_url": "https://myapp.com/api/webhooks/payment-status"
  }'

# Step 5: Customer completes checkout using checkout_data/checkout_url

# Step 6: Verify payment after checkout
curl -X POST http://localhost:8000/v1/payments/{payment_id}/verify \
  -H "Authorization: Bearer sk_test_my-store_xxxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "provider_data": {
      "razorpay_payment_id": "pay_xxx",
      "razorpay_order_id": "order_xxx",
      "razorpay_signature": "sig_xxx"
    }
  }'

# Step 7: Payment service receives provider webhook → marks COMPLETED
# Step 8: Payment service POSTs to your webhook_url with final status
```

### Frontend Checkout Flows

#### Razorpay

```html
<script src="https://checkout.razorpay.com/v1/checkout.js"></script>
<script>
  // After POST /v1/payments returns:
  const options = {
    ...paymentResponse.checkout_data,
    handler: async function(response) {
      await fetch(`${PAYMENT_SERVICE_URL}/v1/payments/${paymentResponse.id}/verify`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${TENANT_API_KEY}`
        },
        body: JSON.stringify({
          provider_data: {
            razorpay_payment_id: response.razorpay_payment_id,
            razorpay_order_id: response.razorpay_order_id,
            razorpay_signature: response.razorpay_signature
          }
        })
      });
    }
  };
  const rzp = new Razorpay(options);
  rzp.open();
</script>
```

#### Stripe

```javascript
// After POST /v1/payments returns with checkout_url:
window.location.href = paymentResponse.checkout_url;

// On return_url page, verify:
const sessionId = new URLSearchParams(window.location.search).get('session_id');
await fetch(`${PAYMENT_SERVICE_URL}/v1/payments/${paymentId}/verify`, {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${TENANT_API_KEY}`
  },
  body: JSON.stringify({
    provider_data: { session_id: sessionId }
  })
});
```

### Backend Integration Examples

#### Node.js / Express

```javascript
const PAYMENT_SERVICE_URL = process.env.PAYMENT_SERVICE_URL;
const TENANT_API_KEY = process.env.PAYMENT_SERVICE_API_KEY;

// Create payment
app.post('/checkout', async (req, res) => {
  const response = await fetch(`${PAYMENT_SERVICE_URL}/v1/payments`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${TENANT_API_KEY}`,
      'Idempotency-Key': `order-${req.body.orderId}`
    },
    body: JSON.stringify({
      amount: req.body.amount,
      currency: 'INR',
      provider: 'razorpay',
      customer: { email: req.body.email },
      return_url: `${process.env.APP_URL}/checkout/complete`,
      webhook_url: `${process.env.APP_URL}/api/webhooks/payment-status`
    })
  });
  const payment = await response.json();
  res.json(payment);
});

// Receive payment status webhook from payment service
app.post('/api/webhooks/payment-status', async (req, res) => {
  const { payment_id, status, amount } = req.body;
  if (status === 'COMPLETED') {
    await db.orders.update({ payment_status: 'paid' }, { where: { payment_id } });
  }
  res.status(200).json({ received: true });
});
```

#### Python / FastAPI

```python
import httpx

PAYMENT_SERVICE_URL = os.getenv("PAYMENT_SERVICE_URL")
TENANT_API_KEY = os.getenv("PAYMENT_SERVICE_API_KEY")

@app.post("/checkout")
async def create_checkout(order: OrderRequest):
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{PAYMENT_SERVICE_URL}/v1/payments",
            headers={
                "Authorization": f"Bearer {TENANT_API_KEY}",
                "Idempotency-Key": f"order-{order.id}",
            },
            json={
                "amount": order.amount,
                "currency": "INR",
                "provider": "razorpay",
                "customer": {"email": order.customer_email},
                "return_url": f"{APP_URL}/checkout/complete",
                "webhook_url": f"{APP_URL}/api/webhooks/payment-status",
            },
        )
    return response.json()

@app.post("/api/webhooks/payment-status")
async def payment_webhook(payload: dict):
    if payload["status"] == "COMPLETED":
        await mark_order_paid(payload["payment_id"])
    return {"received": True}
```

#### Django

```python
# views.py
import requests

PAYMENT_SERVICE_URL = settings.PAYMENT_SERVICE_URL
TENANT_API_KEY = settings.PAYMENT_SERVICE_API_KEY

def create_checkout(request):
    response = requests.post(
        f"{PAYMENT_SERVICE_URL}/v1/payments",
        headers={
            "Authorization": f"Bearer {TENANT_API_KEY}",
            "Idempotency-Key": f"order-{order.id}",
        },
        json={
            "amount": order.amount_paise,
            "currency": "INR",
            "provider": "razorpay",
            "customer": {"email": order.email},
            "return_url": f"{APP_URL}/checkout/complete",
            "webhook_url": f"{APP_URL}/api/webhooks/payment-status",
        },
    )
    return JsonResponse(response.json())

@csrf_exempt
def payment_webhook(request):
    payload = json.loads(request.body)
    if payload["status"] == "COMPLETED":
        Order.objects.filter(payment_id=payload["payment_id"]).update(status="paid")
    return JsonResponse({"received": True})
```

---

## Payment Status Flow

```
                    ┌──────────┐
                    │ PENDING  │ ← Payment created
                    └────┬─────┘
                         │
              ┌──────────┼──────────┐
              │          │          │
         API verify   Webhook    Both fail
         only         only
              │          │          │
              v          v          v
         ┌──────────┐              ┌────────┐
         │PROCESSING│              │ FAILED │
         └────┬─────┘              └────────┘
              │
         Second verification
         arrives (webhook or API)
              │
              v
         ┌──────────┐
         │COMPLETED │
         └────┬─────┘
              │
    ┌─────────┼──────────┐
    │                     │
    v                     v
┌──────────────┐  ┌──────────────────┐
│   REFUNDED   │  │PARTIALLY_REFUNDED│
└──────────────┘  └──────────────────┘
```

**Double verification**: Payments require both API verification (your backend calls `/verify`) and webhook verification (provider sends webhook) to reach `COMPLETED`. This prevents fraud from either side.

---

## Error Handling

All errors return a consistent JSON structure:

```json
{
  "detail": "Human-readable error message",
  "request_id": "unique-request-id"
}
```

| Status Code | Meaning |
|---|---|
| 400 | Bad request / validation error |
| 401 | Missing or invalid API key |
| 403 | API key doesn't have required scope |
| 404 | Resource not found |
| 409 | Conflict (e.g. duplicate idempotency key) |
| 422 | Unprocessable entity |
| 429 | Rate limit exceeded |
| 500 | Internal server error |
| 503 | Provider circuit breaker open |

---

## Rate Limits

| Scope | Default Limit | Window |
|---|---|---|
| Per API key | 100 requests | 60 seconds |
| Tenant creation (per IP) | 5 requests | 60 seconds |
| Webhook reception (per IP per tenant/provider) | 120 requests | 60 seconds |

Rate limit headers are returned on responses:
```http
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 95
X-RateLimit-Reset: 1681545600
```

---

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | Yes | — | PostgreSQL connection string (`postgresql+asyncpg://...`) |
| `REDIS_URL` | Yes | — | Redis connection string |
| `ENCRYPTION_KEY` | Yes | — | 32-byte hex key for credential encryption |
| `ENCRYPTION_KEY_PREVIOUS` | No | — | Previous key for rotation support |
| `WEBHOOK_BASE_URL` | Yes | — | Public URL of this service (for webhook URLs in responses) |
| `RATE_LIMIT_PER_KEY` | No | 100 | Requests per API key per window |
| `RATE_LIMIT_WINDOW_SECONDS` | No | 60 | Rate limit window |
| `WEBHOOK_RATE_LIMIT_PER_IP` | No | 120 | Webhook requests per IP per window |
| `TENANT_CREATE_RATE_LIMIT_PER_IP` | No | 5 | Tenant creation requests per IP per window |
| `STRIPE_WEBHOOK_TOLERANCE_SECONDS` | No | 300 | Stripe signature timestamp tolerance |
| `DEBUG` | No | false | Enable debug mode |

Generate encryption key:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## What To Store In Your Application

| Config Key | Example | Where To Store |
|---|---|---|
| `PAYMENT_SERVICE_URL` | `https://payments.yourcompany.com` | Environment variable |
| `PAYMENT_SERVICE_API_KEY` | `sk_live_my-store_xxxxx` | Secret manager / env var |
| `PAYMENT_SERVICE_TENANT_ID` | `550e8400-...` | Environment variable |

Never expose the API key in frontend code. All payment API calls should go through your backend.

---

## Interactive Tools

| URL | Description |
|---|---|
| `/docs` | Swagger UI — interactive API explorer |
| `/redoc` | ReDoc — readable API documentation |
| `/tools/payment-test` | Browser-based payment testing console |
