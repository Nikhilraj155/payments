# Payment Console State Restoration Design

## Date: 2026-04-23

## Context

The payment test console needs to:
- Use `payment_id` as source of truth (backend data)
- Use `localStorage` for convenience restoration before payment creation
- Auto-resume after callback with real payment status/backend data
- Restore tenant/payment context after callback returns

## Architecture

### Source of Truth Strategy
1. **After callback**: Fetch payment details from backend using `payment_id`
2. **Fallback**: Restore from localStorage if backend fetch fails
3. **Pre-payment**: Save tenant/provider/payment context to localStorage for convenience

### Data Flow

```
[Payment Created] → Save context to localStorage
                        ↓
[User redirected to provider]
                        ↓
[Provider calls return_url with ?payment_id=xxx&status=...]
                        ↓
[Page loads with payment_id param]
                        ↓
[Fetch backend status] → [Success] → Populate fields + restore context
                        ↓
                    [Fail] → Restore from localStorage
```

## localStorage Schema

| Key | Stored Data | Purpose |
|-----|-------------|---------|
| `console_tenant` | `{tenant_name, tenant_slug, api_token}` | Quick tenant switch |
| `console_provider` | `{provider_name, api_key, api_secret}` | Quick provider switch |
| `console_payment` | `{amount, currency, customer_email, return_url}` | Pre-filled payment params |
| `console_return_url` | Current console URL | Auto-return after callback |

## Implementation Details

### 1. localStorage Save Functions
- `saveTenantContext(tenant)` - Save after Step 1 (Create Tenant)
- `saveProviderContext(provider)` - Save after Step 2 (Provider Config)
- `savePaymentParams(params)` - Save after Step 4 (Create Payment)
- `setReturnUrl(url)` - Set auto-return URL before redirecting to provider

### 2. localStorage Restore Functions
- `restoreTenantContext()` - Load on page load
- `restoreProviderContext()` - Load on page load
- `restorePaymentParams()` - Load on page load or after callback

### 3. Callback Handling (On Page Load)
```javascript
// Check for payment_id in URL
const urlParams = new URLSearchParams(window.location.search);
const paymentId = urlParams.get('payment_id');

if (paymentId) {
  // Fetch from backend first
  const backendPayment = await fetchPaymentFromBackend(paymentId);
  
  if (backendPayment) {
    // Use backend data as source of truth
    populateFieldsFromBackend(backendPayment);
    restoreContextFromLocalStorage(); // Fill in remaining fields
  } else {
    // Fallback to localStorage
    restoreAllFromLocalStorage();
  }
}
```

### 4. Backend Fetch
- Endpoint: `GET /v1/payments/{payment_id}` (requires tenant auth)
- Returns: Full payment object with status, provider data, timestamps
- On success: Populate all console fields with real data
- On failure: Fall back to localStorage, show warning

### 5. Auto-Save Triggers
| Step | Trigger | Data Saved |
|------|---------|------------|
| Step 1 | Tenant created | `console_tenant` |
| Step 2 | Provider configured | `console_provider` |
| Step 4 | Payment created | `console_payment` + `payment_id` |

### 6. Restore Triggers
- Page load with no URL params: Restore all contexts
- Page load with `payment_id` param: Fetch backend, restore context
- "Restore" button click: Restore from localStorage

## Console Fields to Populate

| Field | Source (Success) | Source (Fallback) |
|-------|------------------|-------------------|
| `tenantToken` | localStorage | localStorage |
| `tenantId` | Backend `tenant_id` | localStorage |
| `paymentId` | Backend `id` | localStorage |
| `provider` | Backend `provider` | localStorage |
| `amount` | Backend `amount` | localStorage |
| `currency` | Backend `currency` | localStorage |
| `status` | Backend `status` | N/A |
| `provider_order_id` | Backend `provider_order_id` | localStorage |
| `provider_payment_id` | Backend `provider_payment_id` | localStorage |
| `customer_email` | Backend `customer_email` | localStorage |
| `return_url` | Backend `return_url` | localStorage |

## Return URL Configuration

The `return_url` stored with payment will be the console URL with payment_id appended:
```
{console_url}?payment_id={payment_id}
```

On callback, the console page will:
1. Parse `payment_id` from query params
2. Fetch payment status from backend
3. Auto-navigate to appropriate step based on status

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Backend fetch fails | Fallback to localStorage, show warning toast |
| No localStorage data | Show empty form, prompt user to enter manually |
| Payment not found | Show error, clear localStorage for that payment |
| Auth required for fetch | Use saved tenant token from localStorage |

## Testing Checklist

- [ ] Page load with fresh localStorage
- [ ] Page load with saved context
- [ ] Callback return with valid payment_id
- [ ] Callback return with invalid/missing payment_id
- [ ] Backend fetch failure → localStorage fallback
- [ ] Theme switching with context preservation
- [ ] Clear context button works correctly