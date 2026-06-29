# Payment Service Architecture Design

**Date:** 2026-04-06
**Status:** Draft
**Stack:** Python/FastAPI + PostgreSQL
**Deployment:** Docker + Docker Compose

## Overview

A multi-tenant payment service designed to be plugged into any microservice. Supports multiple payment providers (Razorpay, Stripe, Paytm) with a unified API. Handles one-time payments including cards, UPI, netbanking, and wallets using redirect/hosted checkout for minimal PCI compliance scope.

## Requirements

### Functional Requirements
- **Multi-provider support**: Razorpay, Stripe, Paytm (extensible to others)
- **Multi-tenancy**: Each tenant has isolated configuration and credentials
- **Payment operations**: Create, verify, cancel payments
- **Refund operations**: Full and partial refunds
- **Webhook handling**: Process provider callbacks reliably
- **Payment methods**: Cards, UPI, Netbanking, Wallets (one-time only)

### Non-Functional Requirements
- **Idempotency**: Prevent duplicate payments on retries
- **Audit trail**: Complete history of all payment state changes
- **Data localization**: RBI compliance - payment data stored in India
- **Security**: No raw card data handled (redirect/hosted checkout)
- **Reliability**: Graceful handling of provider failures

## High-Level Architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                           Client Microservices                               │
│                    (e-commerce, booking, SaaS apps, etc.)                    │
└─────────────────────────────────┬────────────────────────────────────────────┘
                                  │ REST API + Webhooks
┌─────────────────────────────────▼────────────────────────────────────────────┐
│                         PAYMENT SERVICE                                       │
│                                                                               │
│  ┌─────────────────────────────────────────────────────────────────────────┐ │
│  │                           API Layer                                      │ │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐  │ │
│  │  │  Payment     │  │  Webhook     │  │  Refund      │  │  Tenant     │  │ │
│  │  │  Controller  │  │  Controller  │  │  Controller  │  │  Controller │  │ │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  └─────────────┘  │ │
│  └─────────────────────────────────┬───────────────────────────────────────┘ │
│                                    │                                          │
│  ┌─────────────────────────────────▼───────────────────────────────────────┐ │
│  │                        Service Layer                                     │ │
│  │  ┌──────────────────┐  ┌──────────────────┐  ┌───────────────────────┐  │ │
│  │  │ PaymentOrchest-  │  │ TenantService    │  │ IdempotencyService    │  │ │
│  │  │ rator            │  │ (config, keys)   │  │ (deduplication)       │  │ │
│  │  └────────┬─────────┘  └──────────────────┘  └───────────────────────┘  │ │
│  └───────────┼─────────────────────────────────────────────────────────────┘ │
│              │                                                                │
│  ┌───────────▼─────────────────────────────────────────────────────────────┐ │
│  │                       Provider Adapter Layer                             │ │
│  │  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐          │ │
│  │  │ RazorpayAdapter │  │ StripeAdapter   │  │ PaytmAdapter    │          │ │
│  │  │ - create_order  │  │ - create_session│  │ - initiate_txn  │          │ │
│  │  │ - verify        │  │ - verify        │  │ - verify        │          │ │
│  │  │ - refund        │  │ - refund        │  │ - refund        │          │ │
│  │  └─────────────────┘  └─────────────────┘  └─────────────────┘          │ │
│  └─────────────────────────────────────────────────────────────────────────┘ │
│                                                                               │
│  ┌─────────────────────────────────────────────────────────────────────────┐ │
│  │                         Data Layer                                       │ │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐  │ │
│  │  │  Payments    │  │  Refunds     │  │  Tenants     │  │  Events     │  │ │
│  │  │  (table)     │  │  (table)     │  │  (table)     │  │  (audit)    │  │ │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  └─────────────┘  │ │
│  └─────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        ▼                         ▼                         ▼
┌───────────────┐        ┌───────────────┐        ┌───────────────┐
│   Razorpay    │        │    Stripe     │        │    Paytm      │
│   Gateway     │        │    Gateway    │        │    Gateway    │
└───────────────┘        └───────────────┘        └───────────────┘
```

## Data Model

### Entity Relationship Diagram

```
┌─────────────────┐       ┌─────────────────┐       ┌─────────────────┐
│     tenants     │       │    payments     │       │    refunds      │
├─────────────────┤       ├─────────────────┤       ├─────────────────┤
│ id (PK)         │──┐    │ id (PK)         │──┐    │ id (PK)         │
│ name            │  │    │ tenant_id (FK)  │◀─┘    │ payment_id (FK) │◀─┐
│ slug            │  │    │ idempotency_key │       │ amount          │  │
│ is_active       │  │    │ provider        │       │ reason          │  │
│ created_at      │  │    │ provider_ref    │       │ status          │  │
│ updated_at      │  └───▶│ amount          │       │ provider_ref    │  │
└─────────────────┘       │ currency        │       │ created_at      │  │
                          │ status          │───────│ updated_at      │  │
┌─────────────────┐       │ payment_method  │       └─────────────────┘  │
│ provider_configs│       │ customer_email  │                            │
├─────────────────┤       │ customer_phone  │       ┌─────────────────┐  │
│ id (PK)         │       │ metadata (JSON) │       │ payment_events  │  │
│ tenant_id (FK)  │◀──┐   │ checkout_url    │       ├─────────────────┤  │
│ provider        │   │   │ return_url      │       │ id (PK)         │  │
│ credentials     │   │   │ webhook_url     │       │ payment_id (FK) │◀─┤
│ is_active       │   │   │ created_at      │       │ event_type      │  │
│ is_default      │   │   │ updated_at      │       │ old_status      │  │
│ created_at      │   │   │ completed_at    │       │ new_status      │  │
└─────────────────┘   │   └─────────────────┘       │ provider_data   │  │
                      │                              │ created_at      │  │
┌─────────────────┐   │   ┌─────────────────┐       └─────────────────┘  │
│ idempotency_keys│   │   │ webhook_events  │                            │
├─────────────────┤   │   ├─────────────────┤                            │
│ id (PK)         │   │   │ id (PK)         │                            │
│ tenant_id (FK)  │◀──┴───│ tenant_id (FK)  │                            │
│ key             │       │ provider        │                            │
│ payment_id (FK) │──────▶│ event_type      │                            │
│ response (JSON) │       │ payload (JSON)  │                            │
│ created_at      │       │ processed       │                            │
│ expires_at      │       │ payment_id (FK) │───────────────────────────┘
└─────────────────┘       │ created_at      │
                          └─────────────────┘
```

### Table Definitions

#### tenants
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| name | VARCHAR(255) | Display name |
| slug | VARCHAR(100) | Unique identifier for API |
| is_active | BOOLEAN | Soft disable tenant |
| created_at | TIMESTAMP | Creation time |
| updated_at | TIMESTAMP | Last update time |

#### provider_configs
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| tenant_id | UUID | FK to tenants |
| provider | ENUM | razorpay, stripe, paytm |
| credentials | JSONB | Encrypted API keys/secrets |
| is_active | BOOLEAN | Enable/disable provider |
| is_default | BOOLEAN | Default provider for tenant |
| created_at | TIMESTAMP | Creation time |

#### payments
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| tenant_id | UUID | FK to tenants |
| idempotency_key | VARCHAR(255) | Client-provided dedup key |
| provider | ENUM | razorpay, stripe, paytm |
| provider_ref | VARCHAR(255) | Provider's payment/order ID |
| amount | BIGINT | Amount in smallest unit (paise/cents) |
| currency | VARCHAR(3) | INR, USD, etc. |
| status | ENUM | See Payment States below |
| payment_method | VARCHAR(50) | card, upi, netbanking, wallet |
| customer_email | VARCHAR(255) | Customer email |
| customer_phone | VARCHAR(20) | Customer phone |
| metadata | JSONB | Custom key-value data |
| checkout_url | TEXT | Redirect URL for payment |
| return_url | TEXT | Where to redirect after payment |
| webhook_url | TEXT | Where to send webhooks |
| api_verified | BOOLEAN | True when /verify confirms signature |
| webhook_verified | BOOLEAN | True when webhook confirms capture |
| total_refunded | BIGINT | Total amount refunded (in smallest unit) |
| created_at | TIMESTAMP | Creation time |
| updated_at | TIMESTAMP | Last update time |
| completed_at | TIMESTAMP | When payment completed/failed |

#### refunds
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| payment_id | UUID | FK to payments |
| amount | BIGINT | Refund amount in smallest unit (paise/cents) |
| reason | VARCHAR(255) | Refund reason |
| status | ENUM | pending, processing, completed, failed |
| provider_ref | VARCHAR(255) | Provider's refund ID |
| failure_reason | VARCHAR(500) | Reason if refund failed |
| initiated_by | VARCHAR(100) | Who triggered (user_id or "system") |
| created_at | TIMESTAMP | Creation time |
| updated_at | TIMESTAMP | Last update time |

#### payment_events (Audit Trail)
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| payment_id | UUID | FK to payments |
| event_type | VARCHAR(50) | created, status_changed, etc. |
| old_status | VARCHAR(50) | Previous status |
| new_status | VARCHAR(50) | New status |
| provider_data | JSONB | Raw provider response |
| created_at | TIMESTAMP | Event time |

#### webhook_events
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| tenant_id | UUID | FK to tenants |
| provider | ENUM | razorpay, stripe, paytm |
| provider_event_id | VARCHAR(255) | Provider's event ID for deduplication |
| event_type | VARCHAR(100) | Provider event type |
| payload | JSONB | Raw webhook payload |
| processed | BOOLEAN | Processing status |
| payment_id | UUID | Linked payment (if found) |
| created_at | TIMESTAMP | Receipt time |

#### idempotency_keys
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| tenant_id | UUID | FK to tenants |
| key | VARCHAR(255) | Client-provided key |
| payment_id | UUID | FK to payments |
| response | JSONB | Cached response |
| created_at | TIMESTAMP | Creation time |
| expires_at | TIMESTAMP | Key expiry (24h default) |

#### api_keys
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| tenant_id | UUID | FK to tenants (NULL for admin keys) |
| key_hash | VARCHAR(64) | SHA-256 hash of API key (never store plain) |
| key_prefix | VARCHAR(20) | First 8 chars for identification (sk_live_acme_) |
| name | VARCHAR(100) | Human-readable name ("Order Service Key") |
| environment | ENUM | live, test |
| scopes | JSONB | Permission scopes (e.g., ["payments:create"]) |
| is_active | BOOLEAN | Enable/disable without deleting |
| is_admin | BOOLEAN | True for admin-level API keys |
| last_used_at | TIMESTAMP | Track last usage |
| expires_at | TIMESTAMP | Optional expiry |
| created_at | TIMESTAMP | Creation time |
| revoked_at | TIMESTAMP | When revoked (soft delete) |

### Database Indexes

Critical indexes for query performance:

```sql
-- Payments table
CREATE INDEX idx_payments_tenant_id ON payments(tenant_id);
CREATE INDEX idx_payments_provider_ref ON payments(provider_ref);
CREATE INDEX idx_payments_status_created ON payments(status, created_at) WHERE status IN ('PENDING', 'PROCESSING', 'ATTEMPTED');
CREATE INDEX idx_payments_idempotency ON payments(tenant_id, idempotency_key);

-- Refunds table
CREATE INDEX idx_refunds_payment_id ON refunds(payment_id);
CREATE INDEX idx_refunds_status_created ON refunds(status, created_at) WHERE status IN ('pending', 'processing');

-- Webhook events table
CREATE UNIQUE INDEX idx_webhook_events_provider_event ON webhook_events(provider, provider_event_id);
CREATE INDEX idx_webhook_events_payment_id ON webhook_events(payment_id);

-- Idempotency keys table
CREATE UNIQUE INDEX idx_idempotency_tenant_key ON idempotency_keys(tenant_id, key);
CREATE INDEX idx_idempotency_expires ON idempotency_keys(expires_at);

-- API keys table
CREATE UNIQUE INDEX idx_api_keys_hash ON api_keys(key_hash);
CREATE INDEX idx_api_keys_tenant ON api_keys(tenant_id) WHERE revoked_at IS NULL;

-- Provider configs table
CREATE INDEX idx_provider_configs_tenant ON provider_configs(tenant_id);
CREATE UNIQUE INDEX idx_provider_configs_tenant_provider ON provider_configs(tenant_id, provider);

-- Webhook delivery logs table
CREATE INDEX idx_webhook_delivery_payment ON webhook_delivery_logs(payment_id);
CREATE INDEX idx_webhook_delivery_status ON webhook_delivery_logs(status) WHERE status IN ('pending', 'failed');
```

### Constraints

```sql
-- Ensure admin keys don't have tenant-specific scopes (admin keys are global)
ALTER TABLE api_keys ADD CONSTRAINT chk_admin_key_no_tenant
  CHECK (
    (is_admin = false) OR
    (is_admin = true AND tenant_id IS NULL)
  );

-- Ensure non-admin keys always have a tenant
ALTER TABLE api_keys ADD CONSTRAINT chk_tenant_key_has_tenant
  CHECK (
    (is_admin = true) OR
    (is_admin = false AND tenant_id IS NOT NULL)
  );
```

## Payment State Machine

```
                    ┌─────────────┐
                    │   CREATED   │
                    └──────┬──────┘
                           │ checkout_url generated
                           ▼
                    ┌─────────────┐
         ┌──────────│   PENDING   │──────────┐
         │          └──────┬──────┘          │
         │                 │                 │
         │ user closes     │ user submits    │ provider timeout
         │ popup           │ payment         │
         ▼                 ▼                 ▼
  ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
  │  ATTEMPTED  │   │ PROCESSING  │   │   EXPIRED   │
  └──────┬──────┘   └──────┬──────┘   └─────────────┘
         │                 │
         │ merchant        │
         │ cancels         │
         ▼                 │
  ┌─────────────┐          │
  │  CANCELLED  │          │
  └─────────────┘          │
              ┌────────────┼────────────┐
              │            │            │
              ▼            ▼            ▼
       ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
       │  COMPLETED  │ │   FAILED    │ │ REQUIRES    │
       └──────┬──────┘ └─────────────┘ │  ACTION     │
              │                        └─────────────┘
              │ refund initiated
              ▼
       ┌─────────────┐
       │  REFUNDED   │ (full)
       │ PARTIALLY   │ (partial)
       │  REFUNDED   │
       └─────────────┘
```

### Payment Statuses
| Status | Description |
|--------|-------------|
| CREATED | Payment record created, awaiting checkout URL |
| PENDING | Checkout URL generated, awaiting customer action |
| ATTEMPTED | User opened checkout but closed/abandoned without completing |
| PROCESSING | Customer submitted payment, awaiting confirmation |
| COMPLETED | Payment successful (both API verify + webhook confirmed) |
| FAILED | Payment failed |
| CANCELLED | Payment cancelled by customer or merchant |
| EXPIRED | Payment timed out |
| REQUIRES_ACTION | Additional action needed (3DS, OTP) |
| REFUNDED | Fully refunded |
| PARTIALLY_REFUNDED | Partially refunded |

## API Design

### Base URL
```
https://api.yourservice.com/v1
```

### Authentication
API Key-based authentication with tenant identification:
```
Authorization: Bearer <api_key>
X-Idempotency-Key: <unique_key>  # Required for POST requests
```

**Key Format:** `sk_{environment}_{tenant_slug}_{random}`
- Example: `sk_live_acme_a1b2c3d4e5f6g7h8`
- `sk_live_*` for production, `sk_test_*` for sandbox
- Tenant is derived from the key itself (no separate header needed)

**Key Validation Flow:**
1. Extract key from `Authorization: Bearer <key>` header
2. Hash the key with SHA-256
3. Look up `api_keys` table by hash
4. Verify: `is_active=true`, `revoked_at=null`, `expires_at` not passed
5. Check scopes match the requested operation
6. Update `last_used_at` timestamp
7. Attach tenant context to request

### Endpoints

#### Payments

**Create Payment**
```http
POST /payments
Content-Type: application/json
X-Idempotency-Key: order_12345

{
  "amount": 50000,
  "currency": "INR",
  "provider": "razorpay",        // optional, uses default if not specified
  "customer": {
    "email": "customer@example.com",
    "phone": "+919876543210"
  },
  "metadata": {
    "order_id": "ORD_12345",
    "product": "Premium Plan"
  },
  "return_url": "https://yourapp.com/payment/complete",
  "webhook_url": "https://yourapp.com/webhooks/payment"
}
```

**Response**
```json
{
  "id": "pay_abc123",
  "status": "pending",
  "amount": 50000,
  "currency": "INR",
  "provider": "razorpay",
  "checkout_url": "https://razorpay.com/checkout/abc123",
  "return_url": "https://yourapp.com/payment/complete",
  "expires_at": "2026-04-06T12:00:00Z",
  "created_at": "2026-04-06T11:00:00Z"
}
```

**Get Payment**
```http
GET /payments/{payment_id}
```

**Verify Payment** (after redirect)
```http
POST /payments/{payment_id}/verify
Content-Type: application/json

{
  "provider_data": {
    "razorpay_payment_id": "pay_xyz",
    "razorpay_order_id": "order_xyz",
    "razorpay_signature": "sig_xyz"
  }
}
```

**Cancel Payment**
```http
POST /payments/{payment_id}/cancel
Content-Type: application/json

{
  "reason": "Customer requested cancellation",
  "refund_if_paid": true    // If payment already completed, auto-trigger refund
}
```

**Cancel Logic:**
- If status is PENDING/ATTEMPTED → mark as CANCELLED
- If status is COMPLETED and `refund_if_paid=true` → trigger full refund, then mark CANCELLED
- If status is COMPLETED and `refund_if_paid=false` → return error (cannot cancel paid payment)
- If status is PROCESSING → return error (wait for final status)

**List Payments**
```http
GET /payments?status=completed&from=2026-04-01&to=2026-04-06&limit=50&offset=0
```

#### Refunds

**Create Refund**
```http
POST /payments/{payment_id}/refunds
Content-Type: application/json
X-Idempotency-Key: refund_order_12345

{
  "amount": 25000,           // optional, full refund if not specified
  "reason": "Customer request"
}
```

**Get Refund**
```http
GET /refunds/{refund_id}
```

**List Refunds for Payment**
```http
GET /payments/{payment_id}/refunds
```

#### Webhooks

**Provider Webhook Endpoint**
```http
POST /webhooks/{provider}
```
Internal endpoint that receives webhooks from Razorpay, Stripe, Paytm.

#### Tenants (Admin)

**Create Tenant** (requires Admin API Key)
```http
POST /admin/tenants
Authorization: Bearer <admin_api_key>
```

**Admin Authentication:**
Admin endpoints require a special admin API key (not tenant-scoped). Admin keys:
- Are created during initial setup or by super-admin
- Have `is_admin: true` flag in api_keys table
- Can access any tenant's data
- Are rate-limited more strictly (20 requests/minute)

**Configure Provider**
```http
POST /admin/tenants/{tenant_id}/providers
Content-Type: application/json

{
  "provider": "razorpay",
  "credentials": {
    "key_id": "rzp_live_xxx",
    "key_secret": "xxx"
  },
  "is_default": true
}
```

#### API Key Management

**Create API Key**
```http
POST /admin/tenants/{tenant_id}/api-keys
Content-Type: application/json

{
  "name": "Order Service Production",
  "environment": "live",
  "scopes": ["payments:create", "payments:read", "refunds:create"],
  "expires_at": "2027-04-06T00:00:00Z"
}
```

**Response** (key shown only once)
```json
{
  "id": "key_abc123",
  "key": "sk_live_acme_a1b2c3d4e5f6g7h8i9j0",
  "key_prefix": "sk_live_acme_",
  "name": "Order Service Production",
  "environment": "live",
  "scopes": ["payments:create", "payments:read", "refunds:create"],
  "created_at": "2026-04-06T10:00:00Z"
}
```
⚠️ **Important:** The full `key` is only returned once at creation. Store it securely.

**List API Keys**
```http
GET /admin/tenants/{tenant_id}/api-keys
```
```json
{
  "keys": [
    {
      "id": "key_abc123",
      "key_prefix": "sk_live_acme_a1b2****",
      "name": "Order Service Production",
      "environment": "live",
      "scopes": ["payments:create", "payments:read", "refunds:create"],
      "is_active": true,
      "last_used_at": "2026-04-06T09:30:00Z",
      "created_at": "2026-04-01T10:00:00Z"
    }
  ]
}
```

**Deactivate API Key**
```http
PATCH /admin/tenants/{tenant_id}/api-keys/{key_id}
Content-Type: application/json

{
  "is_active": false
}
```

**Revoke API Key** (permanent)
```http
DELETE /admin/tenants/{tenant_id}/api-keys/{key_id}
```

**Rotate API Key** (create new + schedule old key revocation)
```http
POST /admin/tenants/{tenant_id}/api-keys/{key_id}/rotate
Content-Type: application/json

{
  "revoke_old_after_hours": 24
}
```
```json
{
  "new_key": {
    "id": "key_xyz789",
    "key": "sk_live_acme_newkeynewkey1234",
    "key_prefix": "sk_live_acme_"
  },
  "old_key": {
    "id": "key_abc123",
    "status": "active",
    "scheduled_revocation_at": "2026-04-07T10:00:00Z"
  }
}
```

**Key Rotation Flow:**
```
Day 1: Call /rotate endpoint
        ┌─────────────────────────────────────┐
        │ Both keys active (grace period)     │
        │ Old: sk_live_acme_oldkey... ✓       │
        │ New: sk_live_acme_newkey... ✓       │
        └─────────────────────────────────────┘
                         │
        Update your microservices with new key
                         │
                         ▼
Day 2: Grace period expires, old key auto-revoked
        ┌─────────────────────────────────────┐
        │ Old: sk_live_acme_oldkey... ✗       │
        │ New: sk_live_acme_newkey... ✓       │
        └─────────────────────────────────────┘
```

**Available Scopes:**
| Scope | Description |
|-------|-------------|
| `payments:create` | Create new payments |
| `payments:read` | View payment details |
| `payments:cancel` | Cancel pending payments |
| `refunds:create` | Initiate refunds |
| `refunds:read` | View refund details |
| `webhooks:read` | View webhook events |
| `*` | Full access (admin) |

## Provider Adapter Interface

All provider adapters implement this interface:

```python
from abc import ABC, abstractmethod
from typing import Optional
from dataclasses import dataclass

@dataclass
class PaymentRequest:
    amount: int                    # Amount in smallest unit (paise)
    currency: str                  # INR, USD
    customer_email: str
    customer_phone: Optional[str]
    return_url: str
    metadata: dict

@dataclass
class PaymentResponse:
    provider_ref: str              # Provider's order/payment ID
    checkout_url: str              # Redirect URL
    status: str
    raw_response: dict             # Full provider response

@dataclass
class VerificationRequest:
    payment_id: str
    provider_ref: str
    provider_data: dict            # Signature, etc.

@dataclass
class RefundRequest:
    provider_ref: str              # Original payment's provider ref
    amount: int
    reason: Optional[str]

@dataclass
class RefundResponse:
    provider_ref: str              # Provider's refund ID
    status: str
    raw_response: dict


class PaymentProviderAdapter(ABC):
    """Base interface for all payment provider adapters."""

    @abstractmethod
    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        """Create a payment order and return checkout URL."""
        pass

    @abstractmethod
    async def verify_payment(self, request: VerificationRequest) -> bool:
        """Verify payment signature/status after redirect."""
        pass

    @abstractmethod
    async def get_payment_status(self, provider_ref: str) -> str:
        """Fetch current payment status from provider."""
        pass

    @abstractmethod
    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        """Initiate a refund."""
        pass

    @abstractmethod
    async def get_refund_status(self, provider_ref: str) -> str:
        """Fetch current refund status from provider."""
        pass

    @abstractmethod
    def verify_webhook_signature(self, payload: bytes, signature: str) -> bool:
        """Verify webhook signature from provider."""
        pass

    @abstractmethod
    def parse_webhook_event(self, payload: dict) -> tuple[str, str, dict]:
        """Parse webhook payload. Returns (event_type, payment_ref, data)."""
        pass
```

## Provider-Specific Mappings

### Razorpay

| Our Status | Razorpay Status |
|------------|-----------------|
| PENDING | created |
| ATTEMPTED | (user closed checkout) |
| PROCESSING | attempted |
| COMPLETED | captured/paid |
| FAILED | failed |

**Webhook Events:**
- `order.paid` → COMPLETED
- `payment.captured` → COMPLETED
- `payment.failed` → FAILED
- `payment.authorized` → PROCESSING
- `refund.processed` → Refund COMPLETED
- `refund.failed` → Refund FAILED

### Stripe

| Our Status | Stripe Status |
|------------|---------------|
| PENDING | checkout.session.created |
| ATTEMPTED | checkout.session.expired (incomplete) |
| PROCESSING | payment_intent.processing |
| COMPLETED | checkout.session.completed |
| FAILED | payment_intent.payment_failed |

**Webhook Events:**
- `checkout.session.completed` → COMPLETED
- `checkout.session.expired` → EXPIRED
- `payment_intent.payment_failed` → FAILED
- `charge.refunded` → Refund COMPLETED
- `refund.failed` → Refund FAILED

### Paytm

| Our Status | Paytm Status |
|------------|--------------|
| PENDING | PENDING |
| ATTEMPTED | (user closed checkout) |
| PROCESSING | TXN_SUCCESS (awaiting verification) |
| COMPLETED | TXN_SUCCESS (verified) |
| FAILED | TXN_FAILURE |

**Webhook Events:**
- Transaction callback → Verify and update status
- `REFUND_SUCCESSFUL` → Refund COMPLETED
- `REFUND_FAILED` → Refund FAILED

## Double Verification (Critical)

Payment is marked as COMPLETED only when **both** conditions are satisfied:
1. API verification succeeds (signature valid)
2. Webhook confirms payment captured

### Verification Flags in payments table

Add two columns to track verification:
| Column | Type | Description |
|--------|------|-------------|
| api_verified | BOOLEAN | True when `/verify` endpoint confirms signature |
| webhook_verified | BOOLEAN | True when webhook confirms payment.captured |

### Double Verification Logic

```python
async def verify_payment_from_api(payment_id: str, provider_data: dict) -> Payment:
    """Called from POST /payments/{id}/verify endpoint."""
    payment = await db.get_payment(payment_id)

    # Verify signature with provider
    adapter = get_adapter(payment.provider)
    is_valid = await adapter.verify_payment(VerificationRequest(
        payment_id=payment.id,
        provider_ref=payment.provider_ref,
        provider_data=provider_data
    ))

    if not is_valid:
        raise InvalidSignatureError("Payment signature verification failed")

    # Mark API verified
    payment.api_verified = True

    # Check if we can mark as COMPLETED
    if payment.webhook_verified:
        payment.status = PaymentStatus.COMPLETED
        payment.completed_at = datetime.utcnow()
    else:
        # Webhook not yet received - keep as PROCESSING
        payment.status = PaymentStatus.PROCESSING

    await db.save_payment(payment)
    await create_payment_event(payment, "api_verified")

    return payment


async def process_payment_webhook(payment: Payment, event_type: str, event_data: dict):
    """Called when webhook received from provider."""

    if event_type in ["payment.captured", "order.paid", "checkout.session.completed"]:
        payment.webhook_verified = True

        # Check if we can mark as COMPLETED
        if payment.api_verified:
            payment.status = PaymentStatus.COMPLETED
            payment.completed_at = datetime.utcnow()
        else:
            # API verify not yet called - keep as PROCESSING
            # (Frontend might be slow or user closed before redirect)
            payment.status = PaymentStatus.PROCESSING

        await db.save_payment(payment)
        await create_payment_event(payment, "webhook_verified", event_data)

    elif event_type in ["payment.failed", "payment_intent.payment_failed"]:
        payment.status = PaymentStatus.FAILED
        await db.save_payment(payment)
        await create_payment_event(payment, "payment_failed", event_data)
```

### Handling Edge Cases

| Scenario | Behavior |
|----------|----------|
| API verify succeeds, webhook not received | Status = PROCESSING, wait for webhook |
| Webhook received, API verify not called | Status = PROCESSING, wait for verify call |
| Both succeed | Status = COMPLETED |
| API verify fails | Reject with error, don't update status |
| Webhook says failed | Status = FAILED (regardless of API verify) |
| Neither within timeout | Reconciliation job will check and update |

### Why Double Verification?

1. **Prevents fraud**: Attacker can't fake success by only calling API
2. **Handles network issues**: If frontend fails to call verify, webhook still updates
3. **Audit trail**: Both sources recorded for dispute resolution
4. **Webhook is source of truth**: If webhook says failed, it's failed

## Idempotency Implementation

```python
async def create_payment_with_idempotency(
    tenant_id: str,
    idempotency_key: str,
    request: CreatePaymentRequest
) -> PaymentResponse:

    # 1. Check for existing idempotency key
    existing = await db.get_idempotency_key(tenant_id, idempotency_key)

    if existing:
        if existing.is_processing:
            raise ConflictError("Request is currently being processed")
        return existing.response

    # 2. Create idempotency record (locked)
    await db.create_idempotency_key(
        tenant_id=tenant_id,
        key=idempotency_key,
        status="processing"
    )

    try:
        # 3. Process payment
        payment = await payment_orchestrator.create_payment(tenant_id, request)

        # 4. Store response
        await db.update_idempotency_key(
            tenant_id=tenant_id,
            key=idempotency_key,
            payment_id=payment.id,
            response=payment.to_dict(),
            status="completed"
        )

        return payment

    except Exception as e:
        # 5. Mark as failed (allow retry)
        await db.delete_idempotency_key(tenant_id, idempotency_key)
        raise
```

**Key Rules:**
- Idempotency keys are scoped per tenant
- Keys expire after 24 hours
- Same key + same request body = return cached response
- Same key + different request body = return error
- Failed requests delete the key to allow retry

## Webhook Processing

```python
async def process_webhook(provider: str, payload: bytes, headers: dict):
    # 1. Get adapter
    adapter = get_adapter(provider)

    # 2. Verify signature
    signature = headers.get("X-Razorpay-Signature")  # varies by provider
    if not adapter.verify_webhook_signature(payload, signature):
        raise UnauthorizedError("Invalid webhook signature")

    # 3. Parse event
    data = json.loads(payload)
    event_type, provider_ref, event_data = adapter.parse_webhook_event(data)

    # 4. Store webhook event (for debugging/replay)
    webhook_event = await db.create_webhook_event(
        provider=provider,
        event_type=event_type,
        payload=data
    )

    # 5. Find related payment
    payment = await db.get_payment_by_provider_ref(provider_ref)
    if not payment:
        logger.warning(f"Payment not found for provider_ref: {provider_ref}")
        return {"status": "ignored"}

    # 6. Update webhook event with payment linkage
    await db.update_webhook_event(webhook_event.id, payment_id=payment.id)

    # 7. Process based on event type
    if event_type in ["payment.captured", "checkout.session.completed"]:
        await update_payment_status(payment.id, "completed", event_data)
    elif event_type in ["payment.failed", "payment_intent.payment_failed"]:
        await update_payment_status(payment.id, "failed", event_data)
    elif event_type in ["refund.processed", "charge.refunded"]:
        await update_refund_status(payment.id, event_data)

    # 8. Notify client's webhook URL
    if payment.webhook_url:
        await send_client_webhook(payment.webhook_url, {
            "event": event_type,
            "payment_id": payment.id,
            "status": payment.status,
            "data": event_data
        })

    return {"status": "processed"}
```

## Client Webhook Delivery

When notifying the client's `webhook_url`, implement retry with exponential backoff.

### Webhook Delivery Strategy

```python
from celery import shared_task

@shared_task(
    bind=True,
    max_retries=5,
    default_retry_delay=60,  # Start with 1 minute
    retry_backoff=True,      # Exponential backoff
    retry_backoff_max=3600,  # Max 1 hour between retries
)
def send_client_webhook(self, webhook_url: str, payload: dict, payment_id: str):
    """
    Send webhook to client with retry logic.

    Note: This is a synchronous Celery task. Use synchronous HTTP client
    and database operations (not async/await).

    Retry schedule:
    - Attempt 1: immediate
    - Attempt 2: ~1 minute
    - Attempt 3: ~2 minutes
    - Attempt 4: ~4 minutes
    - Attempt 5: ~8 minutes
    - Give up after 5 attempts
    """
    import httpx  # Use sync client in Celery tasks

    try:
        # Synchronous HTTP call (Celery tasks are sync by default)
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                webhook_url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "X-Webhook-ID": str(uuid.uuid4()),
                    "X-Payment-ID": payment_id,
                    "X-Timestamp": datetime.utcnow().isoformat(),
                },
            )

        # Consider 2xx as success
        if 200 <= response.status_code < 300:
            # Synchronous DB call for Celery
            db_sync.create_webhook_delivery_log(
                payment_id=payment_id,
                url=webhook_url,
                status="delivered",
                response_code=response.status_code,
                attempt=self.request.retries + 1
            )
            return {"status": "delivered"}

        # 4xx - don't retry (client error)
        if 400 <= response.status_code < 500:
            db_sync.create_webhook_delivery_log(
                payment_id=payment_id,
                url=webhook_url,
                status="failed",
                response_code=response.status_code,
                error=f"Client error: {response.status_code}"
            )
            return {"status": "failed", "reason": "client_error"}

        # 5xx - retry
        raise self.retry(exc=Exception(f"Server error: {response.status_code}"))

    except httpx.TimeoutException:
        raise self.retry(exc=Exception("Timeout"))
    except httpx.RequestError as e:
        raise self.retry(exc=e)
    except self.MaxRetriesExceededError:
        db_sync.create_webhook_delivery_log(
            payment_id=payment_id,
            url=webhook_url,
            status="exhausted",
            error="Max retries exceeded"
        )
        # Optionally: alert/notify about failed delivery
        return {"status": "exhausted"}
```

### Webhook Delivery Log Table

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| payment_id | UUID | FK to payments |
| url | TEXT | Client webhook URL |
| status | ENUM | pending, delivered, failed, exhausted |
| response_code | INT | HTTP response code |
| error | TEXT | Error message if failed |
| attempt | INT | Attempt number |
| created_at | TIMESTAMP | Delivery time |

### Manual Webhook Replay

Admin endpoint to manually retry failed webhook deliveries:

```http
POST /admin/payments/{payment_id}/webhooks/replay
```

## Reconciliation

Reconciliation ensures payment records stay in sync with provider status, handling edge cases where webhooks are missed or delayed.

### Reconciliation Job

A scheduled job that runs every 15 minutes to verify and fix payment status mismatches.

```python
async def reconciliation_job():
    """
    Cron job: runs every 15 minutes
    Checks payments stuck in non-terminal states and verifies with provider
    """
    # Find payments stuck in PENDING/PROCESSING for too long
    stuck_payments = await db.get_payments(
        statuses=[PaymentStatus.PENDING, PaymentStatus.PROCESSING],
        older_than=timedelta(minutes=30)
    )

    for payment in stuck_payments:
        try:
            adapter = get_adapter(payment.provider)
            provider_status = await adapter.get_payment_status(payment.provider_ref)

            # Map provider status to our status
            new_status = map_provider_status(payment.provider, provider_status)

            if new_status != payment.status:
                old_status = payment.status
                payment.status = new_status

                if new_status == PaymentStatus.COMPLETED:
                    payment.webhook_verified = True  # Reconciliation acts as webhook
                    payment.completed_at = datetime.utcnow()
                elif new_status == PaymentStatus.FAILED:
                    payment.completed_at = datetime.utcnow()
                elif new_status == PaymentStatus.EXPIRED:
                    payment.completed_at = datetime.utcnow()

                await db.save_payment(payment)
                await create_payment_event(
                    payment,
                    event_type="reconciliation_update",
                    old_status=old_status,
                    new_status=new_status
                )

                logger.info(f"Reconciliation: Payment {payment.id} updated {old_status} → {new_status}")

                # Notify client webhook if status changed to terminal
                if payment.webhook_url and new_status in TERMINAL_STATUSES:
                    await send_client_webhook(payment.webhook_url, {
                        "event": "payment.reconciled",
                        "payment_id": payment.id,
                        "status": new_status,
                        "source": "reconciliation"
                    })

        except ProviderAPIError as e:
            logger.error(f"Reconciliation failed for payment {payment.id}: {e}")
            # Will retry on next run

    # Also check pending refunds
    stuck_refunds = await db.get_refunds(
        statuses=[RefundStatus.PENDING, RefundStatus.PROCESSING],
        older_than=timedelta(hours=1)
    )

    for refund in stuck_refunds:
        try:
            adapter = get_adapter(refund.payment.provider)
            refund_status = await adapter.get_refund_status(refund.provider_ref)

            if refund_status != refund.status:
                old_status = refund.status
                refund.status = refund_status
                await db.save_refund(refund)

                logger.info(f"Reconciliation: Refund {refund.id} updated {old_status} → {refund_status}")

        except ProviderAPIError as e:
            logger.error(f"Reconciliation failed for refund {refund.id}: {e}")
```

### Reconciliation Report

Generate daily reconciliation reports:

```http
GET /admin/reconciliation/report?date=2026-04-06
```

```json
{
  "date": "2026-04-06",
  "summary": {
    "total_payments_checked": 150,
    "mismatches_found": 3,
    "mismatches_fixed": 3,
    "provider_api_errors": 1
  },
  "mismatches": [
    {
      "payment_id": "pay_abc123",
      "old_status": "PROCESSING",
      "new_status": "COMPLETED",
      "fixed_at": "2026-04-06T10:15:00Z"
    }
  ]
}
```

### Terminal vs Non-Terminal States

| Terminal (No reconciliation needed) | Non-Terminal (Needs monitoring) |
|-------------------------------------|--------------------------------|
| COMPLETED | PENDING |
| FAILED | ATTEMPTED |
| CANCELLED | PROCESSING |
| EXPIRED | REQUIRES_ACTION |
| REFUNDED | |
| PARTIALLY_REFUNDED | |

## Provider API Retry Strategy

When calling provider APIs (create payment, verify, refund), implement retry with exponential backoff.

```python
import asyncio
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

class ProviderAPIError(Exception):
    """Raised when provider API call fails."""
    def __init__(self, message: str, retryable: bool = True):
        self.message = message
        self.retryable = retryable


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type(ProviderAPIError),
    before_sleep=lambda retry_state: logger.warning(
        f"Retrying provider API call, attempt {retry_state.attempt_number}"
    )
)
async def call_provider_with_retry(adapter, method: str, *args, **kwargs):
    """
    Call provider adapter method with retry logic.

    Retry strategy:
    - Attempt 1: immediate
    - Attempt 2: wait 1-2 seconds
    - Attempt 3: wait 2-4 seconds
    - Give up after 3 attempts
    """
    try:
        method_func = getattr(adapter, method)
        return await method_func(*args, **kwargs)

    except httpx.TimeoutException:
        raise ProviderAPIError("Provider API timeout", retryable=True)

    except httpx.HTTPStatusError as e:
        if e.response.status_code >= 500:
            # Server error - retry
            raise ProviderAPIError(f"Provider server error: {e.response.status_code}", retryable=True)
        elif e.response.status_code == 429:
            # Rate limited - retry with longer delay
            raise ProviderAPIError("Provider rate limit exceeded", retryable=True)
        else:
            # Client error (4xx) - don't retry
            raise ProviderAPIError(f"Provider client error: {e.response.text}", retryable=False)
```

### Retry Matrix

| Error Type | Retry? | Max Attempts | Backoff |
|------------|--------|--------------|---------|
| Timeout | Yes | 3 | Exponential |
| 5xx Server Error | Yes | 3 | Exponential |
| 429 Rate Limit | Yes | 3 | Exponential (longer) |
| 4xx Client Error | No | 1 | N/A |
| Network Error | Yes | 3 | Exponential |
| Invalid Response | No | 1 | N/A |

## Circuit Breaker

Prevent cascading failures when a provider is down.

```python
from circuitbreaker import circuit

# Circuit breaker configuration per provider
CIRCUIT_CONFIG = {
    "failure_threshold": 5,      # Open after 5 consecutive failures
    "recovery_timeout": 30,      # Try again after 30 seconds
    "expected_exception": ProviderAPIError,
}

class ProviderCircuitBreaker:
    """Circuit breaker wrapper for provider adapters."""

    def __init__(self, provider: str):
        self.provider = provider
        self._breaker = circuit(
            failure_threshold=CIRCUIT_CONFIG["failure_threshold"],
            recovery_timeout=CIRCUIT_CONFIG["recovery_timeout"],
            expected_exception=CIRCUIT_CONFIG["expected_exception"],
            name=f"provider_{provider}"
        )

    @property
    def is_open(self) -> bool:
        return self._breaker.current_state == "open"

    async def call(self, func, *args, **kwargs):
        """Execute function through circuit breaker."""
        if self.is_open:
            raise ProviderUnavailableError(
                f"Provider {self.provider} is temporarily unavailable. "
                "Please try again later or use a different provider."
            )
        try:
            return await self._breaker.call(func, *args, **kwargs)
        except CircuitBreakerError:
            raise ProviderUnavailableError(
                f"Provider {self.provider} circuit breaker is open"
            )


# Usage in payment orchestrator
class PaymentOrchestrator:
    def __init__(self):
        self.circuit_breakers = {
            "razorpay": ProviderCircuitBreaker("razorpay"),
            "stripe": ProviderCircuitBreaker("stripe"),
            "paytm": ProviderCircuitBreaker("paytm"),
        }

    async def create_payment(self, tenant_id: str, request: CreatePaymentRequest):
        adapter = self.get_adapter(request.provider)
        breaker = self.circuit_breakers[request.provider]

        return await breaker.call(adapter.create_payment, request)
```

### Circuit States

```
     ┌─────────────────────────────────────────────────────┐
     │                                                     │
     ▼                                                     │
┌─────────┐  5 failures  ┌─────────┐  30s timeout  ┌─────────────┐
│ CLOSED  │ ───────────► │  OPEN   │ ────────────► │ HALF-OPEN   │
└─────────┘              └─────────┘               └─────────────┘
     ▲                                                     │
     │                         1 success                   │
     └─────────────────────────────────────────────────────┘
                               │
                          1 failure
                               │
                               ▼
                          Back to OPEN
```

| State | Behavior |
|-------|----------|
| CLOSED | Normal operation, requests pass through |
| OPEN | All requests immediately fail with ProviderUnavailableError |
| HALF-OPEN | Allow one test request; success → CLOSED, failure → OPEN |

### Provider Health Endpoint

```http
GET /health/providers
```
```json
{
  "providers": {
    "razorpay": {"status": "healthy", "circuit": "closed"},
    "stripe": {"status": "healthy", "circuit": "closed"},
    "paytm": {"status": "degraded", "circuit": "half-open"}
  }
}
```

## Rate Limiting

Protect the service from abuse and ensure fair usage across tenants.

### Rate Limit Configuration

| Scope | Limit | Window |
|-------|-------|--------|
| Per API Key | 100 requests | 1 minute |
| Per Tenant (all keys) | 500 requests | 1 minute |
| Per IP (unauthenticated) | 10 requests | 1 minute |
| Webhook endpoints | 1000 requests | 1 minute |

### Implementation

```python
from fastapi import Request, HTTPException
from redis import Redis

class RateLimiter:
    def __init__(self, redis: Redis):
        self.redis = redis

    async def check_rate_limit(
        self,
        key: str,
        limit: int,
        window_seconds: int = 60
    ) -> tuple[bool, int, int]:
        """
        Check if request is within rate limit.

        Returns: (allowed, remaining, reset_at)
        """
        now = int(time.time())
        window_start = now - (now % window_seconds)
        redis_key = f"ratelimit:{key}:{window_start}"

        current = await self.redis.incr(redis_key)
        if current == 1:
            await self.redis.expire(redis_key, window_seconds + 1)

        remaining = max(0, limit - current)
        reset_at = window_start + window_seconds

        return current <= limit, remaining, reset_at


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    # Skip rate limiting for health checks
    if request.url.path.startswith("/health"):
        return await call_next(request)

    api_key = request.state.api_key  # Set by auth middleware
    tenant_id = request.state.tenant_id

    # Check per-key limit
    allowed, remaining, reset_at = await rate_limiter.check_rate_limit(
        key=f"key:{api_key.id}",
        limit=100,
        window_seconds=60
    )

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={
                "X-RateLimit-Limit": "100",
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(reset_at),
                "Retry-After": str(reset_at - int(time.time()))
            }
        )

    response = await call_next(request)

    # Add rate limit headers to response
    response.headers["X-RateLimit-Limit"] = "100"
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    response.headers["X-RateLimit-Reset"] = str(reset_at)

    return response
```

### Rate Limit Response

```http
HTTP/1.1 429 Too Many Requests
Content-Type: application/json
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1712404860
Retry-After: 45

{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Too many requests. Please retry after 45 seconds.",
    "retry_after": 45
  }
}
```

## Request Logging

All API requests and responses are logged for debugging and audit purposes.

### Log Structure

```python
@dataclass
class RequestLog:
    request_id: str           # Unique request identifier
    tenant_id: str
    method: str               # GET, POST, etc.
    path: str                 # /v1/payments
    query_params: dict
    request_body: dict        # Sanitized (no secrets)
    response_status: int
    response_body: dict       # Sanitized
    duration_ms: int
    ip_address: str
    user_agent: str
    timestamp: datetime
```

### Logging Middleware

```python
@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id

    start_time = time.time()

    # Read and restore request body
    body = await request.body()
    request._body = body

    # Call the actual endpoint
    response = await call_next(request)

    duration_ms = int((time.time() - start_time) * 1000)

    # Log the request (async, non-blocking)
    asyncio.create_task(log_request(
        request_id=request_id,
        tenant_id=getattr(request.state, 'tenant_id', None),
        method=request.method,
        path=request.url.path,
        query_params=dict(request.query_params),
        request_body=sanitize_body(json.loads(body) if body else {}),
        response_status=response.status_code,
        duration_ms=duration_ms,
        ip_address=request.client.host,
        user_agent=request.headers.get("user-agent", "")
    ))

    # Add request_id to response headers
    response.headers["X-Request-ID"] = request_id

    return response


def sanitize_body(body: dict) -> dict:
    """Remove sensitive fields from request/response body before logging."""
    sensitive_fields = ["key_secret", "api_key", "password", "card_number", "cvv"]
    sanitized = body.copy()

    for field in sensitive_fields:
        if field in sanitized:
            sanitized[field] = "***REDACTED***"

    # Handle nested objects
    if "credentials" in sanitized:
        sanitized["credentials"] = "***REDACTED***"

    return sanitized
```

### Log Storage Options

| Option | Pros | Cons |
|--------|------|------|
| PostgreSQL table | Queryable, transactional | Can grow large |
| File logs + rotation | Simple, fast writes | Harder to query |
| ELK Stack | Powerful search, dashboards | Infrastructure overhead |
| CloudWatch/GCP Logging | Managed, scalable | Vendor lock-in |

Recommendation: Start with PostgreSQL `request_logs` table, move to ELK when volume grows.

### Log Retention

- Keep detailed logs for 30 days
- Keep summary logs for 1 year
- Payment events (`payment_events` table) kept indefinitely for audit

## Project Structure

```
payment-service/
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── README.md
├── alembic/                      # Database migrations
│   ├── alembic.ini
│   └── versions/
├── app/
│   ├── __init__.py
│   ├── main.py                   # FastAPI app entry point
│   ├── config.py                 # Settings/configuration
│   ├── dependencies.py           # Dependency injection
│   │
│   ├── api/                      # API Layer
│   │   ├── __init__.py
│   │   ├── v1/
│   │   │   ├── __init__.py
│   │   │   ├── router.py         # Main router
│   │   │   ├── payments.py       # Payment endpoints
│   │   │   ├── refunds.py        # Refund endpoints
│   │   │   ├── webhooks.py       # Webhook handlers
│   │   │   └── tenants.py        # Tenant management (admin)
│   │   └── middleware/
│   │       ├── __init__.py
│   │       ├── auth.py           # API key authentication
│   │       ├── tenant.py         # Tenant context
│   │       └── idempotency.py    # Idempotency handling
│   │
│   ├── services/                 # Service Layer
│   │   ├── __init__.py
│   │   ├── payment_orchestrator.py
│   │   ├── tenant_service.py
│   │   ├── refund_service.py
│   │   ├── webhook_service.py
│   │   └── reconciliation_service.py
│   │
│   ├── adapters/                 # Provider Adapters
│   │   ├── __init__.py
│   │   ├── base.py               # Abstract base adapter
│   │   ├── razorpay_adapter.py
│   │   ├── stripe_adapter.py
│   │   └── paytm_adapter.py
│   │
│   ├── models/                   # Database Models (SQLAlchemy)
│   │   ├── __init__.py
│   │   ├── tenant.py
│   │   ├── api_key.py
│   │   ├── payment.py
│   │   ├── refund.py
│   │   ├── webhook_event.py
│   │   └── idempotency_key.py
│   │
│   ├── schemas/                  # Pydantic Schemas
│   │   ├── __init__.py
│   │   ├── payment.py
│   │   ├── refund.py
│   │   ├── tenant.py
│   │   └── webhook.py
│   │
│   ├── repositories/             # Data Access Layer
│   │   ├── __init__.py
│   │   ├── payment_repository.py
│   │   ├── refund_repository.py
│   │   └── tenant_repository.py
│   │
│   ├── jobs/                     # Background Jobs
│   │   ├── __init__.py
│   │   ├── reconciliation_job.py # Payment status reconciliation
│   │   └── key_expiry_job.py     # Revoke expired API keys
│   │
│   └── utils/
│       ├── __init__.py
│       ├── encryption.py         # Credential encryption
│       ├── exceptions.py         # Custom exceptions
│       ├── logging.py            # Structured logging
│       └── retry.py              # Retry with backoff utilities
│
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── unit/
│   │   ├── test_adapters/
│   │   └── test_services/
│   └── integration/
│       ├── test_api/
│       └── test_webhooks/
│
└── docs/
    └── superpowers/
        └── specs/
            └── 2026-04-06-payment-service-architecture.md
```

## Security Considerations

### API Key Security
- **Never store plain keys**: Store SHA-256 hash in database
- **Show key only once**: After creation, only display prefix (e.g., `sk_live_acme_a1b2****`)
- **Track last usage**: `last_used_at` helps identify unused keys for cleanup
- **Support multiple keys per tenant**: Enables rotation without downtime
- **Scope-based access**: Each key limited to specific operations
- **Environment separation**: Test keys (`sk_test_*`) cannot access live endpoints
- **Key expiration**: Optional `expires_at` for temporary access

### Credential Storage
- Provider API keys/secrets stored encrypted in `provider_configs.credentials`
- Use AES-256-GCM encryption with key from environment variable
- Never log credentials

### Encryption Key Rotation

To rotate the ENCRYPTION_KEY without breaking existing encrypted credentials:

```python
# 1. Add new key while keeping old key
ENCRYPTION_KEY_CURRENT = os.environ["ENCRYPTION_KEY"]
ENCRYPTION_KEY_PREVIOUS = os.environ.get("ENCRYPTION_KEY_PREVIOUS")  # Optional

# 2. Decryption tries current key first, then previous
def decrypt_credentials(encrypted_data: bytes) -> dict:
    try:
        return decrypt_with_key(encrypted_data, ENCRYPTION_KEY_CURRENT)
    except DecryptionError:
        if ENCRYPTION_KEY_PREVIOUS:
            return decrypt_with_key(encrypted_data, ENCRYPTION_KEY_PREVIOUS)
        raise

# 3. Run migration job to re-encrypt all credentials with new key
async def rotate_encryption_key():
    """One-time job to re-encrypt all credentials with new key."""
    configs = await db.get_all_provider_configs()
    for config in configs:
        # Decrypt with old key (handled by decrypt_credentials)
        plain_creds = decrypt_credentials(config.credentials)
        # Encrypt with new key
        new_encrypted = encrypt_with_key(plain_creds, ENCRYPTION_KEY_CURRENT)
        config.credentials = new_encrypted
        await db.save_provider_config(config)

# 4. After migration completes, remove ENCRYPTION_KEY_PREVIOUS
```

**Rotation Steps:**
1. Generate new encryption key
2. Set `ENCRYPTION_KEY_PREVIOUS` = old key, `ENCRYPTION_KEY` = new key
3. Deploy new config
4. Run `rotate_encryption_key()` migration
5. Remove `ENCRYPTION_KEY_PREVIOUS` from environment

### API Security
- API key authentication required for all endpoints
- Rate limiting: 100 requests/minute per API key
- Request size limit: 1MB
- HTTPS only (enforced at load balancer)
- Inactive/revoked keys rejected immediately

### Webhook Security
- Verify provider signatures on all webhooks
- Store raw webhook payloads for audit
- Idempotent webhook processing (dedupe by event ID)

### Data Protection
- PII (email, phone) encrypted at rest
- Audit log for all data access
- Data localization: All data stored in India-based servers

## Error Handling

### Error Response Format
```json
{
  "error": {
    "code": "PAYMENT_FAILED",
    "message": "Payment was declined by the bank",
    "details": {
      "provider_code": "BAD_REQUEST_ERROR",
      "provider_message": "Card declined"
    }
  },
  "request_id": "req_abc123"
}
```

### Error Codes
| Code | HTTP Status | Description |
|------|-------------|-------------|
| INVALID_REQUEST | 400 | Malformed request |
| UNAUTHORIZED | 401 | Invalid/missing API key |
| FORBIDDEN | 403 | Action not allowed for tenant |
| NOT_FOUND | 404 | Resource not found |
| CONFLICT | 409 | Idempotency conflict |
| PAYMENT_FAILED | 422 | Payment processing failed |
| PROVIDER_ERROR | 502 | Provider API error |
| SERVICE_UNAVAILABLE | 503 | Service temporarily unavailable |

## Deployment Configuration

### docker-compose.yml
```yaml
services:
  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=postgresql://payment:payment@db:5432/payment_service
      - ENCRYPTION_KEY=${ENCRYPTION_KEY}
      - LOG_LEVEL=INFO
      - WEBHOOK_BASE_URL=${WEBHOOK_BASE_URL}
    depends_on:
      - db
      - redis
    restart: unless-stopped

  worker:
    build: .
    command: celery -A app.jobs worker --loglevel=info
    environment:
      - DATABASE_URL=postgresql://payment:payment@db:5432/payment_service
      - ENCRYPTION_KEY=${ENCRYPTION_KEY}
      - REDIS_URL=redis://redis:6379/0
    depends_on:
      - db
      - redis
    restart: unless-stopped

  scheduler:
    build: .
    command: celery -A app.jobs beat --loglevel=info
    environment:
      - DATABASE_URL=postgresql://payment:payment@db:5432/payment_service
      - REDIS_URL=redis://redis:6379/0
    depends_on:
      - db
      - redis
    restart: unless-stopped

  db:
    image: postgres:16-alpine
    volumes:
      - postgres_data:/var/lib/postgresql/data
    environment:
      - POSTGRES_USER=payment
      - POSTGRES_PASSWORD=payment
      - POSTGRES_DB=payment_service
    ports:
      - "5432:5432"
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    restart: unless-stopped

volumes:
  postgres_data:
```

### Scheduled Jobs

| Job | Schedule | Description |
|-----|----------|-------------|
| reconciliation_job | Every 15 minutes | Verify stuck payments with provider |
| key_expiry_job | Every hour | Revoke expired API keys |
| log_cleanup_job | Daily at 2 AM | Archive old request logs |

### Health Check Endpoints

```http
GET /health
```
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "timestamp": "2026-04-06T10:00:00Z"
}
```

```http
GET /health/ready
```
Readiness probe - returns 200 only when:
- Database connection is alive
- Redis connection is alive
- At least one provider is reachable

```http
GET /health/live
```
Liveness probe - returns 200 if the process is running.

### Dockerfile Health Check

```dockerfile
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8000/health/live || exit 1
```

### Environment Variables
| Variable | Description | Required |
|----------|-------------|----------|
| DATABASE_URL | PostgreSQL connection string | Yes |
| REDIS_URL | Redis connection string (for job queue) | Yes |
| ENCRYPTION_KEY | 32-byte key for credential encryption | Yes |
| LOG_LEVEL | Logging level (DEBUG, INFO, WARNING, ERROR) | No |
| WEBHOOK_BASE_URL | Base URL for provider webhooks | Yes |
| RECONCILIATION_INTERVAL_MINUTES | How often to run reconciliation (default: 15) | No |
| REQUEST_LOG_RETENTION_DAYS | Days to keep request logs (default: 30) | No |

## Testing Strategy

### Unit Tests
- Test each adapter in isolation with mocked provider APIs
- Test orchestrator logic with mocked adapters
- Test idempotency service
- Test webhook signature verification

### Integration Tests
- Test full payment flow with provider sandbox accounts
- Test webhook processing end-to-end
- Test database migrations

### Test Configuration
Each provider offers sandbox/test credentials:
- **Razorpay**: Test mode with `rzp_test_*` keys
- **Stripe**: Test mode with `sk_test_*` keys
- **Paytm**: Staging environment

## Edge Cases & Handling

| Edge Case | How It's Handled |
|-----------|------------------|
| Payment success but frontend doesn't call /verify | Webhook updates status; reconciliation job catches any missed webhooks |
| /verify called but webhook delayed | Status stays PROCESSING until webhook arrives; reconciliation job fixes after 30 min |
| Invalid signature on /verify | Reject request, don't update status, log the attempt |
| Duplicate webhook received | `webhook_events.processed` flag prevents duplicate processing |
| Network failure during payment | Webhook is source of truth; reconciliation job verifies with provider |
| Payment captured but DB not updated | Reconciliation job detects mismatch and fixes |
| Provider API timeout during create | Retry 3x with exponential backoff, then fail with PROVIDER_ERROR |
| Refund requested on failed payment | Reject with error "Cannot refund failed payment" |
| Cancel requested on completed payment | If `refund_if_paid=true`, trigger refund first |
| Same idempotency key, different payload | Return 409 Conflict error |
| Webhook received for unknown payment | Log and ignore (payment might be from different system) |
| Tenant API key revoked mid-request | Request completes, subsequent requests rejected |

## Important Principles

1. **Webhook is the source of truth** - Never trust frontend payment success alone
2. **Double verification** - Both API verify AND webhook must confirm for COMPLETED
3. **Idempotent everything** - All operations safe to retry
4. **Design for failure** - Every operation has a recovery path
5. **Audit trail** - Every state change is recorded
6. **Tenant isolation** - Cross-tenant access is impossible by design

## Future Enhancements (Out of Scope)

The following are explicitly out of scope for initial implementation but noted for future:

1. **Smart Routing**: Automatic provider selection based on success rates, fees
2. **Fallback Providers**: Automatic retry with different provider on failure
3. **Subscriptions**: Recurring payments with UPI AutoPay, card tokenization
4. **Split Payments**: Marketplace-style payment splitting
5. **Payouts**: Sending money to bank accounts/UPI
6. **Analytics Dashboard**: Payment metrics and reporting UI
7. **Multi-currency**: Currency conversion and international payments

## API Documentation

FastAPI automatically generates OpenAPI (Swagger) documentation.

### Endpoints

| URL | Description |
|-----|-------------|
| `/docs` | Swagger UI - interactive API explorer |
| `/redoc` | ReDoc - alternative documentation UI |
| `/openapi.json` | OpenAPI 3.0 specification JSON |

### FastAPI Configuration

```python
from fastapi import FastAPI

app = FastAPI(
    title="Payment Service API",
    description="Multi-tenant payment service supporting Razorpay, Stripe, and Paytm",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_tags=[
        {"name": "payments", "description": "Payment operations"},
        {"name": "refunds", "description": "Refund operations"},
        {"name": "webhooks", "description": "Webhook handlers"},
        {"name": "admin", "description": "Admin operations (tenant/key management)"},
        {"name": "health", "description": "Health check endpoints"},
    ]
)
```

## Multi-Region Considerations (Future)

Current design is single-region (India) for RBI data localization compliance. For future multi-region expansion:

| Consideration | Current | Future |
|---------------|---------|--------|
| Database | Single PostgreSQL in India | Read replicas in other regions |
| Data residency | All data in India | Payment data stays in origin region |
| Provider selection | Manual | Auto-select based on customer region |
| Latency | Single region | Edge routing to nearest region |

**Note:** Multi-region is explicitly out of scope for initial implementation but the adapter pattern supports it.

## References

- [Razorpay API Documentation](https://razorpay.com/docs/api/)
- [Stripe API Documentation](https://stripe.com/docs/api)
- [Paytm Payment Gateway](https://business.paytm.com/docs)
- [RBI Master Direction on Payment Aggregators](https://www.rbi.org.in/)
- [PCI DSS Compliance](https://www.pcisecuritystandards.org/)
