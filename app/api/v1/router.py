from fastapi import APIRouter

from app.api.v1 import payments, providers, refunds, tenants, webhooks

router = APIRouter(prefix="/v1")
router.include_router(payments.router, prefix="/payments", tags=["payments"])
router.include_router(refunds.router, prefix="/payments", tags=["refunds"])
router.include_router(webhooks.router, prefix="/webhooks", tags=["webhooks"])
router.include_router(tenants.router, prefix="/tenants", tags=["tenants"])
router.include_router(providers.router, prefix="/providers", tags=["providers"])
