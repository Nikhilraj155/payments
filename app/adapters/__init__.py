from app.adapters.base import (
    PaymentProviderAdapter,
    PaymentRequest,
    PaymentResponse,
    VerificationRequest,
    RefundRequest,
    RefundResponse,
)
from app.adapters.paytm_adapter import PaytmAdapter
from app.adapters.razorpay_adapter import RazorpayAdapter
from app.adapters.stripe_adapter import StripeAdapter
from app.models.enums import Provider


def get_adapter_class(provider: Provider) -> type[PaymentProviderAdapter]:
    adapters: dict[Provider, type[PaymentProviderAdapter]] = {
        Provider.RAZORPAY: RazorpayAdapter,
        Provider.STRIPE: StripeAdapter,
        Provider.PAYTM: PaytmAdapter,
    }
    return adapters[provider]


__all__ = [
    "PaymentProviderAdapter",
    "PaymentRequest",
    "PaymentResponse",
    "VerificationRequest",
    "RefundRequest",
    "RefundResponse",
    "RazorpayAdapter",
    "StripeAdapter",
    "PaytmAdapter",
    "get_adapter_class",
]
