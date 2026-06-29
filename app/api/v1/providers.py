from fastapi import APIRouter

from app.config import get_settings

router = APIRouter()

SUPPORTED_PROVIDERS = [
    {
        "name": "razorpay",
        "display_name": "Razorpay",
        "description": "Indian payment gateway supporting cards, UPI, netbanking, and wallets",
        "supported_currencies": ["INR"],
        "credentials_required": ["key_id", "key_secret", "webhook_secret"],
        "checkout_type": "sdk",
        "webhook_path_template": "/v1/webhooks/{tenant_id}/razorpay",
    },
    {
        "name": "stripe",
        "display_name": "Stripe",
        "description": "Global payment processor supporting cards and bank transfers",
        "supported_currencies": ["INR", "USD", "EUR", "GBP"],
        "credentials_required": ["secret_key", "webhook_secret"],
        "checkout_type": "redirect",
        "webhook_path_template": "/v1/webhooks/{tenant_id}/stripe",
    },
    {
        "name": "paytm",
        "display_name": "Paytm",
        "description": "Indian payment gateway supporting cards, UPI, and netbanking",
        "supported_currencies": ["INR"],
        "credentials_required": ["merchant_id", "merchant_key", "webhook_secret"],
        "checkout_type": "redirect",
        "webhook_path_template": "/v1/webhooks/{tenant_id}/paytm",
    },
]


@router.get("", status_code=200)
async def list_providers():
    """List all supported payment providers and their configuration requirements."""
    base_url = get_settings().webhook_base_url.rstrip("/")
    providers = [
        {**provider, "webhook_url_template": f"{base_url}{provider['webhook_path_template']}"}
        for provider in SUPPORTED_PROVIDERS
    ]
    return {
        "providers": providers,
        "count": len(providers),
    }
