# Payment Console State Restoration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add localStorage-based state persistence with backend fetch fallback for the payment test console. After callback returns, fetch real payment status from backend, restore console fields, and enable auto-resume.

**Architecture:** 
- Save tenant/provider/payment context to localStorage after each step completion
- On page load with `payment_id` in URL, fetch payment from backend first, then restore localStorage
- On page load without URL params, restore from localStorage
- Use backend data as source of truth, localStorage as convenience

**Tech Stack:** Vanilla JavaScript (no framework), localStorage API, Fetch API

---

## File Changes

- **Modify:** `app/static/payment_test_console.html` (lines 329-823)

---

## Task 1: Add localStorage Helper Functions

**Files:**
- Modify: `app/static/payment_test_console.html:327-340` (after toast function, before helpers)

- [ ] **Step 1: Add localStorage helper functions**

Add this block after the toast function (line 357):

```javascript
    // ─── localStorage Helpers ───
    const LS_KEYS = {
      tenant: "console_tenant",
      provider: "console_provider",
      payment: "console_payment",
      returnUrl: "console_return_url"
    };

    function saveTenantContext() {
      const data = {
        tenantName: els.tenantName.value.trim(),
        tenantSlug: els.tenantSlug.value.trim(),
        apiToken: els.tenantToken.value.trim(),
        tenantId: els.tenantId.value.trim()
      };
      localStorage.setItem(LS_KEYS.tenant, JSON.stringify(data));
    }

    function saveProviderContext() {
      const p = els.providerName.value;
      let creds = {};
      if (p === "razorpay") {
        creds = { key_id: $("credRzpKeyId").value.trim(), key_secret: $("credRzpKeySecret").value.trim(), webhook_secret: $("credRzpWebhookSecret").value.trim() };
      } else if (p === "stripe") {
        creds = { secret_key: $("credStripeSecretKey").value.trim(), webhook_secret: $("credStripeWebhookSecret").value.trim() };
      } else if (p === "paytm") {
        creds = { merchant_id: $("credPaytmMid").value.trim(), merchant_key: $("credPaytmKey").value.trim(), environment: $("credPaytmEnv").value };
      }
      const data = { provider: p, credentials: creds };
      localStorage.setItem(LS_KEYS.provider, JSON.stringify(data));
    }

    function savePaymentContext() {
      const data = {
        amount: els.amount.value.trim(),
        currency: els.currency.value.trim(),
        paymentMethod: els.paymentMethod.value.trim(),
        customerEmail: els.customerEmail.value.trim(),
        customerPhone: els.customerPhone.value.trim(),
        idempotencyKey: els.idempotencyKey.value.trim(),
        returnUrl: els.returnUrl.value.trim(),
        clientWebhookUrl: els.clientWebhookUrl.value.trim(),
        metadata: els.paymentMetadata.value.trim(),
        paymentId: els.paymentId.value.trim()
      };
      localStorage.setItem(LS_KEYS.payment, JSON.stringify(data));
    }

    function setReturnUrl() {
      localStorage.setItem(LS_KEYS.returnUrl, window.location.origin + window.location.pathname);
    }

    function restoreTenantContext() {
      const raw = localStorage.getItem(LS_KEYS.tenant);
      if (!raw) return false;
      try {
        const data = JSON.parse(raw);
        if (data.tenantName) els.tenantName.value = data.tenantName;
        if (data.tenantSlug) els.tenantSlug.value = data.tenantSlug;
        if (data.apiToken) els.tenantToken.value = data.apiToken;
        if (data.tenantId) {
          els.tenantId.value = data.tenantId;
          els.webhookTenantId.value = data.tenantId;
        }
        return true;
      } catch { return false; }
    }

    function restoreProviderContext() {
      const raw = localStorage.getItem(LS_KEYS.provider);
      if (!raw) return false;
      try {
        const data = JSON.parse(raw);
        els.providerName.value = data.provider || "razorpay";
        switchCredFields();
        const creds = data.credentials || {};
        if (data.provider === "razorpay") {
          $("credRzpKeyId").value = creds.key_id || "";
          $("credRzpKeySecret").value = creds.key_secret || "";
          $("credRzpWebhookSecret").value = creds.webhook_secret || "";
        } else if (data.provider === "stripe") {
          $("credStripeSecretKey").value = creds.secret_key || "";
          $("credStripeWebhookSecret").value = creds.webhook_secret || "";
        } else if (data.provider === "paytm") {
          $("credPaytmMid").value = creds.merchant_id || "";
          $("credPaytmKey").value = creds.merchant_key || "";
          $("credPaytmEnv").value = creds.environment || "test";
        }
        const whSecret = getWebhookSecretFromFields();
        if (whSecret) els.webhookSecret.value = whSecret;
        return true;
      } catch { return false; }
    }

    function restorePaymentContext() {
      const raw = localStorage.getItem(LS_KEYS.payment);
      if (!raw) return false;
      try {
        const data = JSON.parse(raw);
        if (data.amount) els.amount.value = data.amount;
        if (data.currency) els.currency.value = data.currency;
        if (data.paymentMethod) els.paymentMethod.value = data.paymentMethod;
        if (data.customerEmail) els.customerEmail.value = data.customerEmail;
        if (data.customerPhone) els.customerPhone.value = data.customerPhone;
        if (data.idempotencyKey) els.idempotencyKey.value = data.idempotencyKey;
        if (data.returnUrl) els.returnUrl.value = data.returnUrl;
        if (data.clientWebhookUrl) els.clientWebhookUrl.value = data.clientWebhookUrl;
        if (data.metadata) els.paymentMetadata.value = data.metadata;
        if (data.paymentId) {
          els.paymentId.value = data.paymentId;
          els.verifyPaymentId.value = data.paymentId;
        }
        return true;
      } catch { return false; }
    }

    function clearAllContext() {
      localStorage.removeItem(LS_KEYS.tenant);
      localStorage.removeItem(LS_KEYS.provider);
      localStorage.removeItem(LS_KEYS.payment);
      localStorage.removeItem(LS_KEYS.returnUrl);
    }
```

- [ ] **Step 2: Test the localStorage helpers**

Verify the file saves correctly with no syntax errors.

- [ ] **Step 3: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat(console): add localStorage save/restore helper functions"
```

---

## Task 2: Update Step Functions to Save Context

**Files:**
- Modify: `app/static/payment_test_console.html:411-531`

- [ ] **Step 1: Update createTenant to save context**

After line 422 (toast after tenant creation), add:
```javascript
      saveTenantContext();
```

- [ ] **Step 2: Update addProviderConfig to save context**

After line 448 (toast after provider config), add:
```javascript
      saveProviderContext();
```

- [ ] **Step 3: Update createPayment to save context**

After line 528-529 (fillPayment + toast), add:
```javascript
      savePaymentContext();
```

- [ ] **Step 4: Update openCheckout to set return URL**

At the start of the openCheckout function (line 543), add:
```javascript
      setReturnUrl();
```

- [ ] **Step 5: Update getPayment to save context on refresh**

After line 538 (fillPayment in getPayment), add:
```javascript
      savePaymentContext();
```

- [ ] **Step 6: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat(console): save context to localStorage after each step"
```

---

## Task 3: Add Backend Fetch and Auto-Resume Logic

**Files:**
- Modify: `app/static/payment_test_console.html:795-822` (init section)

- [ ] **Step 1: Rewrite applyCallbackParams for auto-resume**

Replace the existing `applyCallbackParams` function (lines 798-814) with:

```javascript
    async function applyCallbackParams() {
      const params = new URLSearchParams(window.location.search);
      
      // Check for payment_id in URL (from our return_url)
      const paymentId = params.get("payment_id");
      
      // Check for Razorpay native callback params
      const rzpPaymentId = params.get("razorpay_payment_id");
      const rzpOrderId = params.get("razorpay_order_id");
      const rzpSignature = params.get("razorpay_signature");
      
      if (!paymentId && !rzpPaymentId && !rzpOrderId && !rzpSignature) {
        return; // No callback params
      }

      // Try to restore localStorage context first
      const restored = restoreTenantContext() || restoreProviderContext() || restorePaymentContext();
      if (restored) {
        toast("Context restored from localStorage.");
      }

      // Handle Razorpay native params
      if (rzpPaymentId || rzpOrderId || rzpSignature) {
        els.providerName.value = "razorpay";
        els.webhookProvider.value = "razorpay";
        els.providerPaymentId.value = rzpPaymentId || "";
        els.providerOrderId.value = rzpOrderId || "";
        els.providerSignature.value = rzpSignature || "";
        toast("Razorpay callback received.");
      }

      // Fetch from backend if we have payment_id
      if (paymentId) {
        try {
          // Try to fetch using saved tenant token
          const savedTenantToken = JSON.parse(localStorage.getItem(LS_KEYS.tenant) || "{}").apiToken;
          const authHeader = savedTenantToken ? (savedTenantToken.startsWith("Bearer ") ? savedTenantToken : `Bearer ${savedTenantToken}`) : null;
          
          if (authHeader) {
            const res = await fetch(`${apiBase()}/v1/payments/${paymentId}`, {
              headers: { "Authorization": authHeader }
            });
            if (res.ok) {
              const payment = await res.json();
              pretty(els.latestOutput, payment);
              
              // Populate fields from backend (source of truth)
              els.paymentId.value = payment.id || paymentId;
              els.verifyPaymentId.value = payment.id || paymentId;
              els.tenantId.value = payment.tenant_id || els.tenantId.value;
              els.webhookTenantId.value = payment.tenant_id || els.webhookTenantId.value;
              els.amount.value = payment.amount || els.amount.value;
              els.currency.value = payment.currency || els.currency.value;
              els.providerOrderId.value = payment.provider_ref || els.providerOrderId.value;
              els.providerPaymentId.value = payment.provider_payment_id || els.providerPaymentId.value;
              els.customerEmail.value = payment.customer_email || els.customerEmail.value;
              els.returnUrl.value = payment.return_url || els.returnUrl.value;
              
              // Update state with provider info
              state.provider = payment.provider || els.providerName.value;
              
              toast(`Payment status: ${payment.status}`);
              
              // Navigate to appropriate step based on status
              if (payment.status === "COMPLETED" || payment.status === "captured") {
                markDone(5);
                markDone(6);
                markDone(7);
                activateStep(8);
              } else if (payment.status === "PENDING" || payment.status === "processing") {
                markDone(5);
                activateStep(7);
              } else if (payment.status === "CREATED") {
                activateStep(5);
              } else {
                activateStep(4);
              }
              return; // Done with payment_id handling
            } else if (res.status === 404) {
              toast("Payment not found in backend. Using localStorage.", false);
            }
          }
        } catch (e) {
          toast("Backend fetch failed. Using localStorage context.", false);
        }
        
        // Fallback: restore payment_id at least
        els.paymentId.value = paymentId;
        els.verifyPaymentId.value = paymentId;
        activateStep(5);
        return;
      }

      // Only Razorpay params, no payment_id
      markDone(5);
      activateStep(7);
    }
```

- [ ] **Step 2: Update init section**

Update the init section (lines 816-821) to restore context on normal page load:

```javascript
    // ─── Init ───
    (async () => {
      els.apiBase.value = window.location.origin;
      els.tenantSlug.value = `console-${Date.now()}`;
      els.idempotencyKey.value = newKey("pay");
      switchCredFields();
      checkHealth();
      
      // Restore context from localStorage on page load
      restoreTenantContext();
      restoreProviderContext();
      restorePaymentContext();
      
      // Handle callback params (async)
      await applyCallbackParams();
    })();
```

- [ ] **Step 3: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat(console): add backend fetch and auto-resume on callback"
```

---

## Task 4: Add "Clear Context" Button and UI Improvements

**Files:**
- Modify: `app/static/payment_test_console.html`

- [ ] **Step 1: Add clear context button to topbar**

Find the topbar section (around line 86-92) and add a clear button:

```javascript
    <div class="right">
      <button class="btn-ghost" id="clearContextBtn" style="font-size:11px;padding:5px 10px;" title="Clear saved context">Clear</button>
      <span style="font-size:12px;color:var(--muted)">API</span>
      <span class="health-dot" id="healthDot" title="Click to check health"></span>
      <button class="theme-toggle" id="themeToggle" title="Toggle dark mode"></button>
    </div>
```

- [ ] **Step 2: Add clear context button handler**

Add after the health check function (around line 407):

```javascript
    // ─── Clear Context ───
    $("clearContextBtn").addEventListener("click", () => {
      if (confirm("Clear all saved context from localStorage?")) {
        clearAllContext();
        toast("Context cleared.");
      }
    });
```

- [ ] **Step 3: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat(console): add clear context button"
```

---

## Task 5: Update Return URL to Include payment_id

**Files:**
- Modify: `app/static/payment_test_console.html:455-531`

- [ ] **Step 1: Update createPayment to set return URL with payment_id**

Modify the createPayment function to save the return URL with payment_id appended:

```javascript
    async function createPayment() {
      if (!els.idempotencyKey.value.trim()) els.idempotencyKey.value = newKey("pay");
      const data = await api("/v1/payments", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Authorization": tenantAuth(), "Idempotency-Key": els.idempotencyKey.value.trim() },
        body: JSON.stringify({
          amount: Number(els.amount.value), currency: els.currency.value.trim() || "INR",
          provider: els.providerName.value, payment_method: els.paymentMethod.value.trim(),
          customer: { email: els.customerEmail.value.trim(), phone: els.customerPhone.value.trim() },
          metadata: parseJson(els.paymentMetadata.value, "Metadata"),
          return_url: els.returnUrl.value.trim(),
          webhook_url: els.clientWebhookUrl.value.trim() || undefined
        })
      });
      fillPayment(data);
      toast(`Payment created: ${data.status}`);
      
      // Save payment context with return URL pointing back to console
      const consoleReturnUrl = window.location.origin + window.location.pathname + "?payment_id=" + (data.id || els.paymentId.value);
      localStorage.setItem(LS_KEYS.returnUrl, consoleReturnUrl);
      
      markDone(4);
      activateStep(5);
    }
```

- [ ] **Step 2: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat(console): set return URL with payment_id for auto-resume"
```

---

## Testing Checklist

After implementation, verify:

- [ ] Fresh page load with no localStorage → empty form
- [ ] After creating tenant → tenant context saved to localStorage
- [ ] After adding provider → provider context saved to localStorage
- [ ] After creating payment → payment context saved to localStorage
- [ ] Refresh page with saved context → context restored
- [ ] Callback with `?payment_id=xxx` → fetches from backend, populates fields
- [ ] Callback with `?razorpay_payment_id=xxx` → restores Razorpay params
- [ ] Backend fetch fails → falls back to localStorage
- [ ] Clear context button works
- [ ] Theme switching works with context preservation