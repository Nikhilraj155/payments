from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from app.models.enums import Provider


@dataclass
class PaymentRequest:
    """Request to create a payment with provider."""

    amount: int  # Amount in smallest unit (paise)
    currency: str  # INR, USD
    customer_email: Optional[str]
    customer_phone: Optional[str]
    return_url: str
    webhook_url: Optional[str]
    metadata: dict[str, Any]
    payment_id: Optional[str] = None  # Our internal payment UUID (pre-generated)
    public_base_url: Optional[str] = None  # Externally reachable base URL of this service


@dataclass
class PaymentResponse:
    """Response from provider after creating payment."""

    provider_ref: str  # Provider's order/payment ID
    checkout_url: str  # Redirect URL
    status: str
    raw_response: dict[str, Any]  # Full provider response


@dataclass
class VerificationRequest:
    """Request to verify payment."""

    payment_id: str
    provider_ref: str
    provider_data: dict[str, Any]  # Signature, etc.


@dataclass
class RefundRequest:
    """Request to create a refund."""

    provider_payment_ref: str  # Provider's payment ID (not order ID)
    amount: int
    reason: Optional[str]


@dataclass
class RefundResponse:
    """Response from provider after creating refund."""

    provider_ref: str  # Provider's refund ID
    status: str
    raw_response: dict[str, Any]




class PaymentProviderAdapter(ABC):
    """Base interface for all payment provider adapters."""

    provider: Provider

    def __init__(self, credentials: dict[str, Any]):
        """
        Initialize adapter with credentials.

        Args:
            credentials: Provider-specific credentials (decrypted)
        """
        self.credentials = credentials

    @abstractmethod
    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        """
        Create a payment order and return checkout URL.

        Args:
            request: Payment request details

        Returns:
            PaymentResponse with checkout URL
        """
        pass

    @abstractmethod
    async def verify_payment(self, request: VerificationRequest) -> bool:
        """
        Verify payment signature/status after redirect.

        Args:
            request: Verification request with provider data

        Returns:
            True if verification succeeds
        """
        pass

    @abstractmethod
    async def get_payment_status(self, provider_ref: str) -> str:
        """
        Fetch current payment status from provider.

        Args:
            provider_ref: Provider's payment/order ID

        Returns:
            Provider-specific status string
        """
        pass

    @abstractmethod
    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        """
        Initiate a refund.

        Args:
            request: Refund request details

        Returns:
            RefundResponse with provider refund ID
        """
        pass

    @abstractmethod
    async def get_refund_status(self, provider_ref: str) -> str:
        """
        Fetch current refund status from provider.

        Args:
            provider_ref: Provider's refund ID

        Returns:
            Provider-specific refund status
        """
        pass

    @abstractmethod
    def verify_webhook_signature(
        self,
        payload: bytes,
        signature: str,
        webhook_secret: Optional[str] = None,
    ) -> bool:
        """
        Verify webhook signature from provider.

        Args:
            payload: Raw webhook payload bytes
            signature: Signature header value
            webhook_secret: Optional webhook secret (if different from main credentials)

        Returns:
            True if signature is valid
        """
        pass

    @abstractmethod
    def parse_webhook_event(
        self, payload: dict[str, Any]
    ) -> tuple[str, str, str, dict[str, Any]]:
        """
        Parse webhook payload.

        Args:
            payload: Webhook payload dict

        Returns:
            Tuple of (event_id, event_type, payment_ref, event_data)
        """
        pass


