from fastapi.testclient import TestClient

from app.main import app


def test_payment_return_redirects_form_post_to_test_console():
    with TestClient(app) as client:
        response = client.post(
            "/tools/payment-return",
            data={
                "razorpay_payment_id": "pay_123",
                "razorpay_order_id": "order_123",
                "razorpay_signature": "sig_123",
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert (
        response.headers["location"]
        == "/tools/payment-test?razorpay_payment_id=pay_123&razorpay_order_id=order_123&razorpay_signature=sig_123"
    )
