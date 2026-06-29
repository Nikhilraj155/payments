from pathlib import Path


def test_payment_test_console_lists_failed_and_cancelled_payments():
    html = Path("app/static/payment_test_console.html").read_text(encoding="utf-8")

    assert 'id="listPaymentsBtn"' in html
    assert "List Failed/Cancelled Payments" in html
    assert 'api("/v1/payments/failed-cancelled"' in html


def test_payment_test_console_reads_razorpay_callback_query_params():
    html = Path("app/static/payment_test_console.html").read_text(encoding="utf-8")

    assert "new URLSearchParams(window.location.search)" in html
    assert 'params.get("razorpay_payment_id")' in html
    assert 'params.get("razorpay_order_id")' in html
    assert 'params.get("razorpay_signature")' in html
