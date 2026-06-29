# Payment Console Auto-Restore Design

## Overview
Enable `/tools/payment-test` to auto-restore state after callback by:
1. Using same URL with `payment_id` + `status` query params
2. Saving state to localStorage for convenience
3. Fetching real payment status from backend on return

## Data Flow

### On Page Load
```
1. Parse URL query params: payment_id, status
2. If payment_id exists:
   a. Fetch payment from /v1/payments/{payment_id}
   b. Get tenant_id from payment response
   c. Restore tenant/payment context from localStorage
   d. Auto-fill fields and navigate to appropriate step
3. If no payment_id, restore from localStorage only
```

### localStorage Keys
| Key | Content | Purpose |
|-----|---------|---------|
| `console_tenant` | `{slug, api_token}` | Tenant credentials |
| `console_provider` | `{provider, credentials}` | Provider config |
| `console_payment` | `{amount, currency, return_url}` | Last payment params |

### URL Params
| Param | Example | Description |
|-------|----------|-------------|
| `payment_id` | `pay_123` | Payment ID from backend |
| `status` | `success\|failed` | Payment status |

### Auto-Restore Behavior
- **payment_id in URL**: Fetch full payment data, restore all console fields
- **No payment_id**: Restore from localStorage only (convenience)
- **Provider callback**: Same behavior - payment_id + status from provider

### Step Navigation
| Status | Navigate To Step | Auto-Fill |
|--------|------------------|-----------|
| `success` | Step 7 (Verify) | paymentId, provider fields |
| `failed` | Step 7 | Show error |
| `processing` | Step 6 | Show processing state |

## UI Changes

### Additional localStorage Functions
```javascript
// Save console state
function saveConsoleState() {
  localStorage.setItem("console_tenant", JSON.stringify({
    slug: els.tenantSlug.value,
    api_token: els.tenantApiToken.value
  }));
  localStorage.setItem("console_provider", JSON.stringify({
    provider: els.providerName.value,
    // credentials stored separately if needed
  }));
  localStorage.setItem("console_payment", JSON.stringify({
    amount: els.amount.value,
    currency: els.currency.value,
    return_url: els.returnUrl.value
  }));
}

// Restore console state
function restoreConsoleState() {
  const tenant = JSON.parse(localStorage.getItem("console_tenant") || "{}");
  if (tenant.slug) els.tenantSlug.value = tenant.slug;
  if (tenant.api_token) els.tenantApiToken.value = tenant.api_token;
  
  const provider = JSON.parse(localStorage.getItem("console_provider") || "{}");
  if (provider.provider) els.providerName.value = provider.provider;
  
  const payment = JSON.parse(localStorage.getItem("console_payment") || "{}");
  if (payment.amount) els.amount.value = payment.amount;
  if (payment.currency) els.currency.value = payment.currency;
  if (payment.return_url) els.returnUrl.value = payment.return_url;
}
```

### Enhanced applyCallbackParams()
```javascript
async function applyCallbackParams() {
  const params = new URLSearchParams(window.location.search);
  const paymentId = params.get("payment_id");
  const status = params.get("status");
  
  if (paymentId) {
    // Fetch payment from backend
    const tenant = JSON.parse(localStorage.getItem("console_tenant") || "{}");
    if (!tenant.api_token) return; // Need auth
    
    const payment = await api(`/v1/payments/${paymentId}`, {
      headers: { "Authorization": `Bearer ${tenant.api_token}` }
    });
    
    // Auto-fill from backend
    els.paymentId.value = payment.id;
    els.amount.value = payment.amount;
    els.currency.value = payment.currency;
    els.returnUrl.value = payment.return_url || "";
    
    // Also restore other context
    restoreConsoleState();
    
    // Navigate based on status
    if (status === "success") {
      toast("Payment successful! See Step 7.");
      activateStep(7);
    } else if (status === "failed") {
      toast("Payment failed.", false);
      activateStep(7);
    } else {
      activateStep(6);
    }
  }
}
```

### Save on Important Actions
- Save `console_tenant` after Create Tenant
- Save `console_provider` after Add Provider
- Save `console_payment` after Create Payment