# Payment Console Auto-Restore Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable `/tools/payment-test` to auto-restore state after callback by saving state to localStorage and fetching payment data from backend.

**Architecture:** Add localStorage save/restore functions and enhance the callback handler to fetch payment from backend and auto-fill console fields.

**Tech Stack:** Vanilla JavaScript (no framework changes needed)

---

### Task 1: Add localStorage Save/Restore Functions

**Files:**
- Modify: `app/static/payment_test_console.html:680-750`

- [ ] **Step 1: Read current JS section around line 680**

Run: `read app/static/payment_test_console.html offset 670 limit 100`
Find the section where other utility functions are defined.

- [ ] **Step 2: Add save/restore functions after utility functions**

Add these functions before the `// ─── Init ───` comment:

```javascript
// ─── LocalStorage State Management ───
function saveTenantState() {
  localStorage.setItem("console_tenant", JSON.stringify({
    slug: els.tenantSlug.value,
    api_token: els.tenantApiToken.value
  }));
}

function saveProviderState() {
  localStorage.setItem("console_provider", JSON.stringify({
    provider: els.providerName.value
  }));
}

function savePaymentState() {
  localStorage.setItem("console_payment", JSON.stringify({
    amount: els.amount.value,
    currency: els.currency.value,
    return_url: els.returnUrl.value
  }));
}

function restoreConsoleState() {
  const tenant = JSON.parse(localStorage.getItem("console_tenant") || "{}");
  if (tenant.slug) els.tenantSlug.value = tenant.slug;
  if (tenant.api_token) els.tenantApiToken.value = tenant.api_token;
  
  const provider = JSON.parse(localStorage.getItem("console_provider") || "{}");
  if (provider.provider) {
    els.providerName.value = provider.provider;
    switchCredFields();
  }
  
  const payment = JSON.parse(localStorage.getItem("console_payment") || "{}");
  if (payment.amount) els.amount.value = payment.amount;
  if (payment.currency) els.currency.value = payment.currency;
  if (payment.return_url) els.returnUrl.value = payment.return_url;
}

function clearConsoleState() {
  localStorage.removeItem("console_tenant");
  localStorage.removeItem("console_provider");
  localStorage.removeItem("console_payment");
}
```

- [ ] **Step 3: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat: add localStorage save/restore functions for console state"
```

---

### Task 2: Enhance applyCallbackParams for Auto-Restore

**Files:**
- Modify: `app/static/payment_test_console.html:797-816`

- [ ] **Step 1: Read current applyCallbackParams function**

Run: `read app/static/payment_test_console.html offset 797 limit 30`

- [ ] **Step 2: Replace with enhanced version**

Replace the existing `applyCallbackParams` function with:

```javascript
// ─── Handle Callback URL Params (auto-resume) ───
async function applyCallbackParams() {
  const params = new URLSearchParams(window.location.search);
  
  // Check for payment_id from callback (our redirect)
  let paymentId = params.get("payment_id");
  let status = params.get("status");
  
  // Check for Razorpay callback params (provider redirect)
  if (!paymentId) {
    paymentId = params.get("razorpay_payment_id");
    if (paymentId) {
      els.providerPaymentId.value = paymentId;
      els.providerOrderId.value = params.get("razorpay_order_id") || "";
      els.providerSignature.value = params.get("razorpay_signature") || "";
      els.providerName.value = "razorpay";
      els.webhookProvider.value = "razorpay";
    }
  }
  
  // Auto-restore from localStorage first
  restoreConsoleState();
  
  if (paymentId) {
    // Fetch payment from backend to get real status
    const tenant = JSON.parse(localStorage.getItem("console_tenant") || "{}");
    if (tenant.api_token) {
      try {
        const payment = await api(`/v1/payments/${paymentId}`, {
          headers: { "Authorization": `Bearer ${tenant.api_token}` }
        });
        
        // Auto-fill from backend data
        els.paymentId.value = payment.id;
        els.verifyPaymentId.value = payment.id;
        els.amount.value = payment.amount;
        els.currency.value = payment.currency;
        els.returnUrl.value = payment.return_url || "";
        
        // Determine status from query param or backend
        const paymentStatus = status || payment.status;
        
        if (paymentStatus === "success") {
          toast("Payment successful! See Step 7.");
          markDone(5);
          activateStep(7);
        } else if (paymentStatus === "failed") {
          toast("Payment failed.", false);
          activateStep(7);
        } else {
          activateStep(6);
        }
      } catch (e) {
        // If API call fails, still try to show payment based on URL params
        if (status === "success") {
          toast("Payment successful! See Step 7.");
          markDone(5);
          activateStep(7);
        } else if (status === "failed") {
          toast("Payment failed.", false);
          activateStep(7);
        }
      }
    } else {
      // No tenant in localStorage, restore what we can from URL
      if (status === "success") {
        toast("Payment successful! No saved state - enter payment ID to verify.");
        activateStep(7);
      } else if (status === "failed") {
        toast("Payment failed. No saved state.", false);
        activateStep(7);
      }
    }
  }
}
```

- [ ] **Step 3: Make function async in init call**

Ensure the init call handles async properly. Look for line ~816 where applyCallbackParams is called.

- [ ] **Step 4: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat: enhance callback handler to fetch payment from backend"
```

---

### Task 3: Call Save Functions After Important Actions

**Files:**
- Modify: `app/static/payment_test_console.html`

- [ ] **Step 1: Find createTenant function and add save**

Search for `async function createTenant()` and add `saveTenantState()` after successful creation:
```javascript
// After: toast(`Created tenant: ${data.slug}, token: ${data.api_token}`);
saveTenantState();
```

- [ ] **Step 2: Find addProviderConfig function and add save**

Search for `async function addProviderConfig()` and add `saveProviderState()` after successful addition.

- [ ] **Step 3: Find createPayment function and add save**

Search for `async function createPayment()` and add `savePaymentState()` after successful creation.

- [ ] **Step 4: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat: save console state after tenant/provider/payment creation"
```

---

### Task 4: Add Clear State Button (Optional UX)

**Files:**
- Modify: `app/static/payment_test_console.html`

- [ ] **Step 1: Add clear button in topbar**

Add a clear state button next to the theme toggle in the topbar:
```html
<button class="btn-ghost" id="clearStateBtn" style="font-size:11px;padding:4px 10px">Clear</button>
```

- [ ] **Step 2: Wire the button**

Add in the JS section:
```javascript
wire("clearStateBtn", () => {
  if (confirm("Clear all saved state?")) {
    clearConsoleState();
    toast("State cleared");
  }
});
```

- [ ] **Step 3: Commit**

```bash
git add app/static/payment_test_console.html
git commit -m "feat: add clear state button for user convenience"
```

---

### Verification

Run: `python -m pytest tests/test_payment_test_console.py -v`

Expected: All existing tests pass.

Manual test: Open `/tools/payment-test` in browser, create a test payment, complete the flow, then simulate callback by visiting `/tools/payment-test?payment_id=xxx&status=success` - page should restore state and navigate to Step 7.