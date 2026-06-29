# Admin Tenant Payment List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an admin-only API that lists cancelled and failed payments for a supplied tenant id, with optional status filtering.

**Architecture:** Extend the existing tenant-facing routing layer with one admin-only read endpoint, keep the query logic in `PaymentOrchestrator`, and reuse the existing payment response schema so the new endpoint matches current payment payloads. Cover the behavior with focused route and service tests before implementing the code.

**Tech Stack:** FastAPI, SQLAlchemy asyncio, Pydantic, pytest, pytest-asyncio

---

### Task 1: Add failing tests for admin listing

**Files:**
- Modify: `tests/test_payment_orchestrator.py`
- Create: `tests/test_admin_payment_endpoints.py`

- [ ] Write a failing orchestrator test for listing one tenant's `FAILED` and `CANCELLED` payments in descending creation order.
- [ ] Write failing endpoint tests for admin access and non-admin rejection.
- [ ] Run only the new tests and confirm they fail because the route/service method does not exist yet.

### Task 2: Implement admin tenant payment listing

**Files:**
- Modify: `app/services/payment_orchestrator.py`
- Modify: `app/api/v1/tenants.py`
- Modify: `app/schemas/payment.py`

- [ ] Add a small query schema or parser for the optional status filter with defaults limited to `FAILED` and `CANCELLED`.
- [ ] Add an orchestrator method that selects payments for the requested tenant and statuses.
- [ ] Add an admin-only `GET /v1/tenants/{tenant_id}/payments` endpoint that returns the filtered payments.

### Task 3: Verify behavior

**Files:**
- Test: `tests/test_payment_orchestrator.py`
- Test: `tests/test_admin_payment_endpoints.py`

- [ ] Re-run the targeted tests and confirm they pass.
- [ ] Run a broader payment/tenant test slice to catch regressions around auth and payment responses.
