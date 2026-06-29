# How To Use This Payment Microservice In Any Project

This guide explains how to use this payment microservice from any other software project step by step.

It covers:
- how to start the service
- how to generate admin and tenant keys
- how to create tenants and provider configs
- how another frontend or backend should call the service
- how to use Razorpay checkout
- how to verify payments, webhooks, refunds, and cancels

## 1. What This Service Does

This microservice is a separate payment backend.

Your other project should not talk directly to Razorpay, Stripe, or Paytm secrets unless you intentionally want frontend checkout behavior.

Instead:
- your project calls this payment service
- this payment service creates and tracks payments
- this payment service stores tenant-specific provider credentials
- this payment service verifies provider callbacks and webhooks

## 2. Start The Service

From the project root:

```powershell
docker compose up -d --build
```

Check services:

```powershell
docker compose ps
```

Open:

```text
http://localhost:8000/health
http://localhost:8000/docs
http://localhost:8000/tools/payment-test
```

## 3. Configure Environment

Create a local `.env` from `.env.example` and fill:

```env
DATABASE_URL=postgresql+asyncpg://...
REDIS_URL=redis://localhost:6379/0
ENCRYPTION_KEY=<32-byte-hex>
WEBHOOK_BASE_URL=http://localhost:8000
```

For production:
- use a managed database
- use real Redis
- use a generated encryption key
- use a public webhook base URL

## 4. Generate The Admin API Key

This admin key is used only for admin APIs like:
- creating tenants
- adding provider configs
- creating tenant API keys

Generate it from this project:

```powershell
python .\create_admin_key_sync.py --create-new
```

It prints something like:

```text
Authorization: Bearer sk_test_admin_xxxxx
```

Use:

```http
Authorization: Bearer sk_test_admin_xxxxx
```

## 4.1 One-Command Tenant Onboarding

If a new company joins and you want to set everything up quickly, use:

```powershell
python .\scripts\onboard_tenant.py `
  --name "ABC Travels" `
  --slug "abc-travels" `
  --provider razorpay `
  --credentials-json "{\"key_id\":\"rzp_live_xxxxx\",\"key_secret\":\"your_secret\",\"webhook_secret\":\"your_webhook_secret\"}" `
  --key-name "ABC Travels Production Key" `
  --environment live
```

This command will:
- create the tenant
- save that company's provider credentials
- create a tenant API key
- print the exact values the integrating software should store

Example output:

```text
PAYMENT_SERVICE_BASE_URL=http://localhost:8000
PAYMENT_SERVICE_TENANT_ID=tenant-uuid
PAYMENT_SERVICE_TENANT_KEY=sk_live_abc-travels_xxxxx
```

That means the company's software can start calling the payment microservice immediately using its own tenant key.

## 5. Create A Tenant

Each client application, merchant, or company should usually be a tenant.

API:

```http
POST /v1/tenants
```

Payload:

```json
{
  "name": "My Merchant",
  "slug": "my-merchant"
}
```

Response example:

```json
{
  "id": "tenant-uuid",
  "name": "My Merchant",
  "slug": "my-merchant",
  "is_active": true,
  "created_at": "..."
}
```

Save the `tenant_id`.

## 6. Add Provider Credentials For The Tenant

API:

```http
POST /v1/tenants/{tenant_id}/providers
```

### Razorpay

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

### Stripe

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

### Paytm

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

## 7. Create A Tenant API Key

This is the key your other project should use for payment/refund APIs.

API:

```http
POST /v1/tenants/{tenant_id}/api-keys
```

Payload:

```json
{
  "name": "Frontend App Key",
  "environment": "test",
  "scopes": [
    "payments:write",
    "payments:read",
    "refunds:write",
    "refunds:read"
  ],
  "expires_at": null
}
```

Response example:

```json
{
  "id": "api-key-uuid",
  "key_prefix": "sk_test_...",
  "name": "Frontend App Key",
  "environment": "test",
  "scopes": [
    "payments:write",
    "payments:read",
    "refunds:write",
    "refunds:read"
  ],
  "is_active": true,
  "created_at": "...",
  "key": "sk_test_xxxxx"
}
```

Save the `key`.

This is your tenant token.

## 8. Which Token To Use

### Admin or tenant-owner token

Use for:
- `POST /v1/tenants` (open — no auth required)
- `POST /v1/tenants/{tenant_id}/providers` (requires tenant-owner or admin key)
- `POST /v1/tenants/{tenant_id}/api-keys` (requires tenant-owner or admin key)

### Tenant token

Use for:
- `POST /v1/payments`
- `GET /v1/payments/{payment_id}`
- `POST /v1/payments/{payment_id}/verify`
- `POST /v1/payments/{payment_id}/cancel`
- `POST /v1/payments/{payment_id}/refunds`

## 9. Create A Payment From Another Project

Your other project should call:

```http
POST /v1/payments
```

Headers:

```http
Authorization: Bearer sk_test_xxxxx
Idempotency-Key: pay-order-1001
```

Payload:

```json
{
  "amount": 100,
  "currency": "INR",
  "provider": "razorpay",
  "payment_method": "card",
  "customer": {
    "email": "customer@example.com",
    "phone": "9876543210"
  },
  "metadata": {
    "order_id": "order-1001",
    "note": "Checkout payment",
    "merchant_name": "My App"
  },
  "return_url": "http://localhost:3000/payment/success",
  "webhook_url": "http://localhost:3000/webhooks/payment"
}
```

Response example:

```json
{
  "id": "payment-uuid",
  "status": "PENDING",
  "amount": 100,
  "currency": "INR",
  "provider": "razorpay",
  "provider_ref": "order_xxxxx",
  "checkout_url": "...",
  "checkout_data": {
    "provider": "razorpay",
    "key": "rzp_test_xxxxx",
    "order_id": "order_xxxxx",
    "amount": 100,
    "currency": "INR",
    "callback_url": "http://localhost:3000/payment/success",
    "prefill": {
      "email": "customer@example.com",
      "contact": "9876543210"
    },
    "notes": {
      "order_id": "order-1001"
    }
  },
  "return_url": "http://localhost:3000/payment/success"
}
```

Save:
- `payment.id`
- `provider_ref`
- `checkout_data`

## 10. Recommended Razorpay Frontend Flow

For Razorpay, use the response `checkout_data` in your frontend.

Example:

```html
<script src="https://checkout.razorpay.com/v1/checkout.js"></script>
```

```js
const paymentResponse = await createPaymentFromService();

const options = {
  ...paymentResponse.checkout_data,
  handler: async function (response) {
    await fetch(`http://localhost:8000/v1/payments/${paymentResponse.id}/verify`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer sk_test_xxxxx"
      },
      body: JSON.stringify({
        provider_payment_id: response.razorpay_payment_id,
        provider_order_id: response.razorpay_order_id,
        signature: response.razorpay_signature
      })
    });
  }
};

const rzp = new Razorpay(options);
rzp.open();
```

This is the closest flow to a normal Razorpay frontend integration.

## 11. Verify The Payment

After successful checkout, call:

```http
POST /v1/payments/{payment_id}/verify
```

Payload:

```json
{
  "provider_payment_id": "pay_xxxxx",
  "provider_order_id": "order_xxxxx",
  "signature": "razorpay_signature"
}
```

Possible status transitions:
- `PENDING` -> `PROCESSING`
- `PROCESSING` -> `COMPLETED`
- `PENDING` -> `FAILED`

This service uses double verification:
- API verify
- webhook verify

So many successful payments will temporarily show `PROCESSING` until webhook verification also completes.

## 12. Webhook Integration

Provider webhooks should point to:

```text
/v1/webhooks/{tenant_id}/{provider}
```

Example Razorpay webhook URL:

```text
https://your-domain.com/v1/webhooks/<tenant_id>/razorpay
```

Important:
- localhost will not work for real webhooks
- use a public URL or tunnel like ngrok

Example:

```powershell
ngrok http 8000
```

Then configure Razorpay webhook URL with the ngrok domain.

## 13. Refund A Payment

After payment is completed:

```http
POST /v1/payments/{payment_id}/refunds
```

Headers:

```http
Authorization: Bearer sk_test_xxxxx
Idempotency-Key: refund-order-1001
```

Payload:

```json
{
  "amount": 100,
  "reason": "Customer requested refund"
}
```

## 14. Cancel A Payment

For pending payments:

```http
POST /v1/payments/{payment_id}/cancel
```

Payload:

```json
{
  "reason": "Customer cancelled checkout",
  "refund_if_paid": false
}
```

If payment is already completed and you want cancel with refund:

```json
{
  "reason": "Customer requested cancellation after payment",
  "refund_if_paid": true
}
```

## 15. Idempotency Best Practice

Always send a unique `Idempotency-Key` for each logical operation.

Examples:

```text
pay-order-1001
refund-order-1001
cancel-order-1001
```

If the same payment request is retried, send the same idempotency key.

## 16. Recommended Testing Strategy

### Basic API testing

Use:

```text
http://localhost:8000/docs
```

### Browser-based testing

Use:

```text
http://localhost:8000/tools/payment-test
```

### Automated smoke testing

Run:

```powershell
python scripts\smoke_test_api.py
python scripts\live_smoke_test.py
```

## 17. Typical Integration Order In Another Project

If you are integrating from another frontend or backend project, use this order:

1. Start this payment microservice
2. Generate admin key
3. Create tenant
4. Add provider config
5. Create tenant API key
6. Store tenant API key in your integrating project config
7. Call `POST /v1/payments`
8. Open provider checkout in frontend
9. Call verify API after payment success
10. Receive webhook on this service
11. Query payment status using `GET /v1/payments/{payment_id}`
12. Call refund or cancel when needed

## 18. What To Store In The Integrating Project

Your other project should usually store:
- payment service base URL
- tenant API token
- tenant id
- selected provider name

Do not store provider key secrets in normal frontend code.

### Important

The tenant API key should usually be stored in the integrating project's backend or secret manager.

That software should automatically send:

```http
Authorization: Bearer sk_live_or_test_xxxxx
```

on every payment/refund request.

So users should not manually type the tenant key every time.

## 19. Common Problems

### `Tenant API key required`

You used admin token on payment APIs.

### `Invalid API key`

You used:
- token id
- hashed key
- expired key

instead of the raw `sk_test_...` key.

### `Webhook payment not found`

The webhook `order_id` does not match the saved `provider_ref`.

### Payment stays `PROCESSING`

Usually one verification succeeded but not both:
- verify API succeeded
- webhook not received

or:
- webhook received
- verify API not called

## 20. Recommended Production Setup

For production:
- use HTTPS
- use a public webhook URL
- rotate keys
- keep admin token restricted
- use separate tenants for each client/business
- keep tenant API key server-side only when possible
- monitor payment events and webhook failures

---

If you want, the next improvement can be:
- adding this guide link to `README.md`
- adding Postman collection examples
- adding frontend sample code for Razorpay, Stripe, and Paytm
