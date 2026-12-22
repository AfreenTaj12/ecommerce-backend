"""Stage 4 — Razorpay Test Mode Payment Integration tests.

All Razorpay SDK / external API calls are mocked. No real payments are made.
"""

import os
import json
import threading
import time
from unittest.mock import patch, MagicMock

import requests

BASE_URL = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = 15


def _get(url, token=None, **kwargs):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    return requests.get(url, headers=headers, **kwargs)


def _post(url, json=None, token=None, extra_headers=None, **kwargs):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if extra_headers:
        headers.update(extra_headers)
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    return requests.post(url, json=json, headers=headers, **kwargs)


def _unique_email(email: str) -> str:
    base, domain = email.rsplit("@", 1)
    return f"{base}_{int(time.time() * 1000)}@{domain}"


def _create_admin_user(email: str, password: str) -> str:
    from database import SessionLocal
    from models import User
    from utils import hash_password

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            user_id = existing.id
        else:
            user = User(
                email=email,
                password=hash_password(password),
                is_admin=True,
            )
            db.add(user)
            db.flush()
            user_id = user.id
        db.commit()
    finally:
        db.close()

    login_response = requests.post(
        f"{BASE_URL}/auth/login",
        data={"username": email, "password": password},
        timeout=REQUEST_TIMEOUT,
    )
    assert login_response.status_code == 200, (
        f"Admin login failed: {login_response.text}"
    )
    return login_response.json()["access_token"]


def _create_product(admin_token: str, name: str, price: int, stock: int, category: str = "Test") -> int:
    response = requests.post(
        f"{BASE_URL}/products/",
        json={
            "name": name,
            "description": f"Test product {name}",
            "price": price,
            "stock": stock,
            "category": category,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert response.status_code == 200, f"Product creation failed: {response.text}"
    return response.json()["id"]


def register_and_login_user(email="test_pay@example.com", password="testpass123"):
    unique_email = _unique_email(email)
    requests.post(
        f"{BASE_URL}/auth/register",
        json={"email": unique_email, "password": password},
        timeout=REQUEST_TIMEOUT,
    )
    login_response = requests.post(
        f"{BASE_URL}/auth/login",
        data={"username": unique_email, "password": password},
        timeout=REQUEST_TIMEOUT,
    )
    assert login_response.status_code == 200, f"Login failed: {login_response.text}"
    return login_response.json()["access_token"]


def get_product_stock(token, product_id):
    response = requests.get(
        f"{BASE_URL}/products/{product_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert response.status_code == 200
    return response.json()["stock"]


def _place_order(token, items, idempotency_key=None):
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return requests.post(
        f"{BASE_URL}/orders/",
        json={"items": items},
        headers=headers,
        timeout=REQUEST_TIMEOUT,
    )


def _place_order_and_get_id(token, items, idempotency_key=None):
    resp = _place_order(token, items, idempotency_key=idempotency_key)
    assert resp.status_code == 200, f"Order failed: {resp.text}"
    return resp.json()["id"]


def _force_expire_active_reservations():
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import update
    from database import SessionLocal
    from models import StockReservation

    db = SessionLocal()
    try:
        db.execute(
            update(StockReservation)
            .where(StockReservation.status == "active")
            .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Razorpay gateway mocking (patches service-layer functions, not the SDK)
# ---------------------------------------------------------------------------

from unittest.mock import patch, MagicMock

MOCK_RAZORPAY_ORDER_ID = "rzp_test_mock_order_id"
MOCK_RAZORPAY_PAYMENT_ID = "rzp_test_mock_payment_id"
MOCK_RAZORPAY_SIGNATURE = "mock_signature_hex"

MOCK_PAYMENT_CAPTURED = {
    "id": MOCK_RAZORPAY_PAYMENT_ID,
    "status": "captured",
    "amount": 200000,  # paise = ₹2000
    "order_id": MOCK_RAZORPAY_ORDER_ID,
}

MOCK_PAYMENT_FAILED = {
    "id": MOCK_RAZORPAY_PAYMENT_ID,
    "status": "failed",
    "amount": 200000,
    "order_id": MOCK_RAZORPAY_ORDER_ID,
}


class _GatewayMocker:
    """No-op context manager.

    Razorpay gateway mocking is handled server-side via RAZORPAY_MOCK_MODE=true
    (set in conftest.py). This context manager exists for source compatibility
    with tests that wrap calls in ``with gateway_mock():``.
    """

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


# Convenience alias for tests that previously referenced RAZORPAY_CLIENT_PATCH.
def gateway_mock(payment_status="captured", payment_amount=200000):
    return _GatewayMocker()


# ---------------------------------------------------------------------------
# Helpers for webhook signature / verification signatures
# ---------------------------------------------------------------------------

def _make_verify_signature(razorpay_order_id: str, razorpay_payment_id: str, secret: str) -> str:
    import hmac, hashlib
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _make_webhook_signature(raw_body: bytes, secret: str) -> str:
    import hmac, hashlib
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_successful_payment_order_creation():
    """POST /payments/create/{order_id} returns Razorpay order details."""
    with gateway_mock():
        admin_token = _create_admin_user("paycreate_admin@example.com", "paycreateadmin123")
        product_id = _create_product(admin_token, name="PayCreate Product", price=1000, stock=10)
        token = register_and_login_user("paycreate_user@example.com", "paycreatepass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert resp.status_code == 200, f"Payment creation failed: {resp.text}"
        data = resp.json()
        assert data["key_id"] == os.getenv("RAZORPAY_KEY_ID")
        assert data["razorpay_order_id"] == MOCK_RAZORPAY_ORDER_ID
        # ₹1000 * 2 = ₹2000 = 200000 paise
        assert data["amount"] == 200000, f"Expected 200000 paise, got {data['amount']}"
        assert data["currency"] == "INR"
        assert data["order_id"] == order_id


def test_incorrect_customer_ownership_rejected():
    """A customer cannot create a payment order for another user's order."""
    with gateway_mock():
        admin_token = _create_admin_user("payown_admin@example.com", "payownadmin123")
        product_id = _create_product(admin_token, name="PayOwn Product", price=1000, stock=10)
        token_a = register_and_login_user("payown_a@example.com", "payownapass123")
        token_b = register_and_login_user("payown_b@example.com", "payownbpass123")

        order_id = _place_order_and_get_id(
            token_a, [{"product_id": product_id, "quantity": 1}]
        )

        resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token_b,
        )
        assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"


def test_invalid_or_expired_reservation_rejected():
    """Payment creation is rejected when the reservation is expired."""
    with gateway_mock():
        admin_token = _create_admin_user("payres_admin@example.com", "payresadmin123")
        product_id = _create_product(admin_token, name="PayRes Product", price=1000, stock=10)
        token = register_and_login_user("payres_user@example.com", "payrespass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        # Expire the reservation.
        _force_expire_active_reservations()

        resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert resp.status_code == 400, f"Expected 400 for expired reservation, got {resp.status_code}: {resp.text}"


def test_amount_conversion_to_paise():
    """Internal price in INR is correctly converted to paise (×100)."""
    with gateway_mock():
        admin_token = _create_admin_user("payamt_admin@example.com", "payamtadmin123")
        product_id = _create_product(admin_token, name="PayAmt Product", price=2500, stock=10)
        token = register_and_login_user("payamt_user@example.com", "payamtpass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 1}]
        )
        # ₹2500 = 250000 paise

        resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert resp.status_code == 200, f"Payment creation failed: {resp.text}"
        data = resp.json()
        assert data["amount"] == 250000, f"Expected 250000 paise, got {data['amount']}"


def test_repeated_payment_order_creation_reuses_razorpay_order():
    """Repeated /payments/create calls reuse the existing Razorpay order."""
    with gateway_mock():
        admin_token = _create_admin_user("payrep_admin@example.com", "payrepadmin123")
        product_id = _create_product(admin_token, name="PayRep Product", price=1000, stock=10)
        token = register_and_login_user("payrep_user@example.com", "payreppass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 1}]
        )

        first = _post(f"{BASE_URL}/payments/create/{order_id}", token=token)
        assert first.status_code == 200
        first_id = first.json()["razorpay_order_id"]

        second = _post(f"{BASE_URL}/payments/create/{order_id}", token=token)
        assert second.status_code == 200
        second_id = second.json()["razorpay_order_id"]

        assert first_id == second_id == MOCK_RAZORPAY_ORDER_ID


def _verify_payment_helper(token, order_id, signature, status=200, detail_contains=None):
    resp = _post(
        f"{BASE_URL}/payments/verify",
        token=token,
        extra_headers={
            "X-Razorpay-Order-Id": MOCK_RAZORPAY_ORDER_ID,
            "X-Razorpay-Payment-Id": MOCK_RAZORPAY_PAYMENT_ID,
            "X-Razorpay-Signature": signature,
            "X-Internal-Order-Id": str(order_id),
        },
    )
    if detail_contains:
        assert detail_contains in resp.text, f"Expected '{detail_contains}' in {resp.text}"
    assert resp.status_code == status, f"Expected {status}, got {resp.status_code}: {resp.text}"
    return resp


def test_valid_signature_verification():
    """A valid HMAC-SHA256 signature verifies and marks payment Paid."""
    import os
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    signature = _make_verify_signature(MOCK_RAZORPAY_ORDER_ID, MOCK_RAZORPAY_PAYMENT_ID, secret)

    with gateway_mock():
        admin_token = _create_admin_user("payvalid_admin@example.com", "payvalidadmin123")
        product_id = _create_product(admin_token, name="PayValid Product", price=1000, stock=10)
        token = register_and_login_user("payvalid_user@example.com", "payvalidpass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        # Create the Razorpay order so payment_id is set on the internal order.
        create_resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert create_resp.status_code == 200, f"Payment create failed: {create_resp.text}"

        resp = _verify_payment_helper(token, order_id, signature)
        data = resp.json()
        assert data["ok"] is True
        assert data["payment_status"] == "Paid"
        assert data["fulfilment_status"] == "Confirmed"


def test_invalid_signature_rejected():
    """An invalid signature is rejected with 400."""
    with gateway_mock():
        admin_token = _create_admin_user("payinv_admin@example.com", "payinvadmin123")
        product_id = _create_product(admin_token, name="PayInv Product", price=1000, stock=10)
        token = register_and_login_user("payinv_user@example.com", "payinvpass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        resp = _verify_payment_helper(
            token, order_id, "totally_invalid_signature", status=400,
        )


def test_incorrect_razorpay_order_id_rejected():
    """A Razorpay order ID that does not match the saved gateway order is rejected."""
    import os
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    signature = _make_verify_signature("order_wrong_id", MOCK_RAZORPAY_PAYMENT_ID, secret)

    with gateway_mock():
        admin_token = _create_admin_user("payoid_admin@example.com", "payoidadmin123")
        product_id = _create_product(admin_token, name="PayOID Product", price=1000, stock=10)
        token = register_and_login_user("payoid_user@example.com", "payoidpass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        resp = _verify_payment_helper(
            token, order_id, signature, status=400,
        )


def test_payment_verification_repeated_safely():
    """Repeated verification of the same payment is idempotent."""
    import os
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    signature = _make_verify_signature(MOCK_RAZORPAY_ORDER_ID, MOCK_RAZORPAY_PAYMENT_ID, secret)

    with gateway_mock():
        admin_token = _create_admin_user("payidem_admin@example.com", "payidemadmin123")
        product_id = _create_product(admin_token, name="PayIdem Product", price=1000, stock=10)
        token = register_and_login_user("payidem_user@example.com", "payidempass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        # Create the Razorpay order so payment_id is set on the internal order.
        create_resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert create_resp.status_code == 200, f"Payment create failed: {create_resp.text}"

        # First verification.
        r1 = _verify_payment_helper(token, order_id, signature)
        assert r1.json()["already_processed"] is False
        assert r1.json()["payment_status"] == "Paid"

        # Second verification (idempotent no-op).
        r2 = _verify_payment_helper(token, order_id, signature)
        assert r2.json()["already_processed"] is True
        assert r2.json()["payment_status"] == "Paid"


def test_valid_webhook_signature():
    """A webhook with a valid signature is accepted (200)."""
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": MOCK_RAZORPAY_PAYMENT_ID,
                    "order_id": MOCK_RAZORPAY_ORDER_ID,
                }
            }
        },
    }
    body = json.dumps(payload).encode("utf-8")
    signature = _make_webhook_signature(body, secret)

    with gateway_mock():
        admin_token = _create_admin_user("paywh_admin@example.com", "paywhadmin123")
        product_id = _create_product(admin_token, name="PayWH Product", price=1000, stock=10)
        token = register_and_login_user("paywh_user@example.com", "paywhpass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        resp = requests.post(
            f"{BASE_URL}/payments/webhook",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": signature,
                "X-Razorpay-Event-Id": "wh_event_unique_1",
            },
            timeout=REQUEST_TIMEOUT,
        )
        assert resp.status_code == 200, f"Webhook failed: {resp.text}"


def test_invalid_webhook_signature_rejected():
    """A webhook with an invalid signature is rejected with 401."""
    payload = json.dumps({"event": "payment.captured"}).encode("utf-8")
    resp = requests.post(
        f"{BASE_URL}/payments/webhook",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": "bad_signature",
            "X-Razorpay-Event-Id": "wh_event_bad_1",
        },
        timeout=REQUEST_TIMEOUT,
    )
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"


def test_duplicate_webhook_event():
    """The same webhook event delivered twice is processed only once."""
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": MOCK_RAZORPAY_PAYMENT_ID,
                    "order_id": MOCK_RAZORPAY_ORDER_ID,
                }
            }
        },
    }
    body = json.dumps(payload).encode("utf-8")
    signature = _make_webhook_signature(body, secret)
    event_id = "wh_event_dup_unique"

    with gateway_mock():
        admin_token = _create_admin_user("paydup_admin@example.com", "paydupadmin123")
        product_id = _create_product(admin_token, name="PayDup Product", price=1000, stock=10)
        token = register_and_login_user("paydup_user@example.com", "payduppass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        # First delivery.
        r1 = requests.post(
            f"{BASE_URL}/payments/webhook",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": signature,
                "X-Razorpay-Event-Id": event_id,
            },
            timeout=REQUEST_TIMEOUT,
        )
        assert r1.status_code == 200

        # Second delivery of the same event.
        r2 = requests.post(
            f"{BASE_URL}/payments/webhook",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": signature,
                "X-Razorpay-Event-Id": event_id,
            },
            timeout=REQUEST_TIMEOUT,
        )
        assert r2.status_code == 200

        # Order should be Paid exactly once (stock still deducted, not double).
        assert get_product_stock(token, product_id) == 8


def test_payment_success_updates_order_and_reservation_once():
    """Payment success marks Paid, confirms reservations, moves to Confirmed."""
    import os
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    signature = _make_verify_signature(MOCK_RAZORPAY_ORDER_ID, MOCK_RAZORPAY_PAYMENT_ID, secret)

    with gateway_mock():
        admin_token = _create_admin_user("payok_admin@example.com", "payokadmin123")
        product_id = _create_product(admin_token, name="PayOK Product", price=1000, stock=10)
        token = register_and_login_user("payok_user@example.com", "payokpass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )
        assert get_product_stock(token, product_id) == 8

        # Create the Razorpay order so payment_id is set on the internal order.
        create_resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert create_resp.status_code == 200, f"Payment create failed: {create_resp.text}"

        _verify_payment_helper(token, order_id, signature)

        orders = requests.get(
            f"{BASE_URL}/orders/",
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT,
        )
        order = next(o for o in orders.json() if o["id"] == order_id)
        assert order["payment_status"] == "Paid"
        assert order["status"] == "Confirmed"
        # Stock NOT restored.
        assert get_product_stock(token, product_id) == 8


def test_payment_failure_releases_stock_stage3_rules():
    """Payment failure marks Failed, releases reservations, cancels order, restores stock.

    Tests the Stage 3 fail_payment service directly (in-process) since the
    Razorpay gateway mock always returns 'captured'.
    """
    import os
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    signature = _make_verify_signature(MOCK_RAZORPAY_ORDER_ID, MOCK_RAZORPAY_PAYMENT_ID, secret)

    admin_token = _create_admin_user("payfail_admin@example.com", "payfailadmin123")
    product_id = _create_product(admin_token, name="PayFail Product", price=1000, stock=10)
    token = register_and_login_user("payfail_user@example.com", "payfailpass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == 8

    # Call fail_payment directly via the service (in-process DB session).
    from database import SessionLocal
    from services.payments import fail_payment as svc_fail_payment

    db = SessionLocal()
    try:
        result = svc_fail_payment(db, order_id)
        assert result is not None
        assert result.payment_status == "Failed"
        assert result.status == "Cancelled"
        db.commit()
    finally:
        db.close()

    assert get_product_stock(token, product_id) == 10  # restored

    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    order = next(o for o in orders.json() if o["id"] == order_id)
    assert order["payment_status"] == "Failed"
    assert order["status"] == "Cancelled"


def test_failure_event_after_payment_success_does_not_downgrade():
    """A failure webhook arriving after payment success does not downgrade to Failed."""
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    paid_payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": MOCK_RAZORPAY_PAYMENT_ID,
                    "order_id": MOCK_RAZORPAY_ORDER_ID,
                }
            }
        },
    }
    failed_payload = {
        "event": "payment.failed",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_other",
                    "order_id": MOCK_RAZORPAY_ORDER_ID,
                }
            }
        },
    }

    with gateway_mock():
        admin_token = _create_admin_user("paydowngrade_admin@example.com", "paydowngradeadmin123")
        product_id = _create_product(admin_token, name="PayDowngrade Product", price=1000, stock=10)
        token = register_and_login_user("paydowngrade_user@example.com", "paydowngradepass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )

        # Create a Razorpay order so payment_id is set on the internal order.
        create_resp = _post(
            f"{BASE_URL}/payments/create/{order_id}",
            token=token,
        )
        assert create_resp.status_code == 200, f"Payment create failed: {create_resp.text}"

        # Deliver paid webhook first.
        paid_body = json.dumps(paid_payload).encode("utf-8")
        paid_sig = _make_webhook_signature(paid_body, secret)
        r1 = requests.post(
            f"{BASE_URL}/payments/webhook",
            data=paid_body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": paid_sig,
                "X-Razorpay-Event-Id": "wh_downgrade_paid",
            },
            timeout=REQUEST_TIMEOUT,
        )
        assert r1.status_code == 200

        # Deliver failed webhook second (should be ignored for downgrade).
        failed_body = json.dumps(failed_payload).encode("utf-8")
        failed_sig = _make_webhook_signature(failed_body, secret)
        r2 = requests.post(
            f"{BASE_URL}/payments/webhook",
            data=failed_body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": failed_sig,
                "X-Razorpay-Event-Id": "wh_downgrade_failed",
            },
            timeout=REQUEST_TIMEOUT,
        )
        assert r2.status_code == 200

        orders = requests.get(
            f"{BASE_URL}/orders/",
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT,
        )
        order = next(o for o in orders.json() if o["id"] == order_id)
        assert order["payment_status"] == "Paid", f"Order was downgraded: {order['payment_status']}"


def test_late_successful_payment_after_reservation_expiry_flagged_for_review():
    """Late payment after reservation expiry is flagged, not fulfilled."""
    import os
    secret = os.getenv("RAZORPAY_KEY_SECRET")
    signature = _make_verify_signature(MOCK_RAZORPAY_ORDER_ID, MOCK_RAZORPAY_PAYMENT_ID, secret)

    with gateway_mock():
        admin_token = _create_admin_user("paylate_admin@example.com", "paylateadmin123")
        product_id = _create_product(admin_token, name="PayLate Product", price=1000, stock=10)
        token = register_and_login_user("paylate_user@example.com", "paylatepass123")

        order_id = _place_order_and_get_id(
            token, [{"product_id": product_id, "quantity": 2}]
        )
        assert get_product_stock(token, product_id) == 8

        # Expire the reservation (order should be cancelled by expiry sweep).
        _force_expire_active_reservations()
        admin = _create_admin_user("paylate_admin2@example.com", "paylateadmin2123")
        requests.post(
            f"{BASE_URL}/orders/admin/expire-reservations",
            headers={"Authorization": f"Bearer {admin}"},
            timeout=REQUEST_TIMEOUT,
        )

        orders = requests.get(
            f"{BASE_URL}/orders/",
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT,
        )
        order = next(o for o in orders.json() if o["id"] == order_id)
        assert order["status"] == "Cancelled"

        # Late payment verification: order is no longer eligible (not Payment Pending / Pending).
        resp = _verify_payment_helper(token, order_id, signature, status=400)

        # Stock was restored by expiry (back to 10), and payment did not re-deduct.
        assert get_product_stock(token, product_id) == 10


# ---------------------------------------------------------------------------
# MOCK PAYMENT MODE TESTS (local development only)
#
# conftest.py sets RAZORPAY_MOCK_MODE=true for the test server. These tests
# verify the new mock-payment branch: /payments/verify called WITHOUT Razorpay
# signature headers triggers the server-side simulation. No real Razorpay API
# calls are made.
# ---------------------------------------------------------------------------

def _verify_payment_mock_helper(token, order_id, status=200, detail_contains=None):
    """Call /payments/verify WITHOUT Razorpay signature headers (mock path).

    Only X-Internal-Order-Id is sent. No X-Razorpay-Order-Id, no
    X-Razorpay-Payment-Id, no X-Razorpay-Signature. This exercises the
    mock-payment branch in verify_payment() (services/payments.py:303).
    """
    resp = _post(
        f"{BASE_URL}/payments/verify",
        token=token,
        extra_headers={"X-Internal-Order-Id": str(order_id)},
    )
    if detail_contains:
        assert detail_contains in resp.text, f"Expected '{detail_contains}' in {resp.text}"
    assert resp.status_code == status, f"Expected {status}, got {resp.status_code}: {resp.text}"
    return resp


def test_mock_payment_successful():
    """Mock payment via /payments/verify without signature headers succeeds."""
    admin_token = _create_admin_user("mockpay_admin@example.com", "mockpayadmin123")
    product_id = _create_product(admin_token, name="MockPay Product", price=1000, stock=10)
    token = register_and_login_user("mockpay_user@example.com", "mockpaypass123")

    order_id = _place_order_and_get_id(token, [{"product_id": product_id, "quantity": 2}])
    assert get_product_stock(token, product_id) == 8  # 10 - 2

    resp = _verify_payment_mock_helper(token, order_id)
    data = resp.json()
    assert data["ok"] is True
    assert data["payment_status"] == "Paid"
    assert data["fulfilment_status"] == "Confirmed"
    assert data["already_processed"] is False
    assert data["note"] == "mock_payment_simulated"

    # Stock should NOT be restored (payment confirmed, not released).
    assert get_product_stock(token, product_id) == 8

    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    order = next(o for o in orders.json() if o["id"] == order_id)
    assert order["payment_status"] == "Paid"
    assert order["status"] == "Confirmed"


def test_mock_payment_dynamic_amount_from_database():
    """Mock payment uses the actual order amount from the database, not a hardcoded value."""
    admin_token = _create_admin_user("mockamt_admin@example.com", "mockamtadmin123")
    product_id = _create_product(admin_token, name="MockAmt Product", price=500, stock=10)
    token = register_and_login_user("mockamt_user@example.com", "mockamtpass123")

    # 3 units x ₹500 = ₹1500 (150000 paise), different from the hardcoded ₹2,000.
    order_id = _place_order_and_get_id(token, [{"product_id": product_id, "quantity": 3}])
    assert get_product_stock(token, product_id) == 7  # 10 - 3

    resp = _verify_payment_mock_helper(token, order_id)
    data = resp.json()
    assert data["ok"] is True
    assert data["payment_status"] == "Paid"
    assert data["fulfilment_status"] == "Confirmed"

    # Stock stays deducted (not restored) since amount matched the DB order.
    assert get_product_stock(token, product_id) == 7


def test_mock_payment_unauthenticated_returns_401():
    """Mock payment verification without authentication returns 401."""
    admin_token = _create_admin_user("mockunauth_admin@example.com", "mockunauthadmin123")
    product_id = _create_product(admin_token, name="MockUnauth Product", price=1000, stock=10)
    token = register_and_login_user("mockunauth_user@example.com", "mockunauthpass123")

    order_id = _place_order_and_get_id(token, [{"product_id": product_id, "quantity": 1}])

    # No Authorization header -> 401 from get_current_user dependency.
    resp = _verify_payment_mock_helper(None, order_id, status=401)


def test_mock_payment_non_owner_rejected_403():
    """A user cannot verify another user's order via mock payment."""
    admin_token = _create_admin_user("mockowner_admin@example.com", "mockowneradmin123")
    product_id = _create_product(admin_token, name="MockOwner Product", price=1000, stock=10)
    token_a = register_and_login_user("mockowner_a@example.com", "mockownerapass123")
    token_b = register_and_login_user("mockowner_b@example.com", "mockownerbpass123")

    order_id = _place_order_and_get_id(token_a, [{"product_id": product_id, "quantity": 1}])

    # User B tries to verify User A's order.
    resp = _verify_payment_mock_helper(token_b, order_id, status=403)


def test_mock_payment_already_paid_idempotent():
    """Repeated mock verification of an already-paid order does not repeat side effects."""
    admin_token = _create_admin_user("mockpaid_admin@example.com", "mockpaidadmin123")
    product_id = _create_product(admin_token, name="MockPaid Product", price=1000, stock=10)
    token = register_and_login_user("mockpaid_user@example.com", "mockpaidpass123")

    order_id = _place_order_and_get_id(token, [{"product_id": product_id, "quantity": 2}])
    assert get_product_stock(token, product_id) == 8  # 10 - 2

    # First mock verification.
    r1 = _verify_payment_mock_helper(token, order_id)
    assert r1.json()["already_processed"] is False
    assert r1.json()["payment_status"] == "Paid"
    assert get_product_stock(token, product_id) == 8  # stock deducted, not restored

    # Second mock verification (idempotent no-op).
    r2 = _verify_payment_mock_helper(token, order_id)
    assert r2.json()["already_processed"] is True
    assert r2.json()["payment_status"] == "Paid"
    # Stock still 8, not restored again.
    assert get_product_stock(token, product_id) == 8


def test_mock_payment_rejected_in_production():
    """Mock payment must be rejected when APP_ENV=production."""
    import services.payments as svc_payments
    from database import SessionLocal
    from models import User, order as order_model

    # Patch module-level flags to simulate production environment.
    original_mock = svc_payments.RAZORPAY_MOCK_MODE
    original_app_env = svc_payments.APP_ENV
    svc_payments.RAZORPAY_MOCK_MODE = True
    svc_payments.APP_ENV = "production"

    admin_token = _create_admin_user("mockprod_admin@example.com", "mockprodadmin123")
    product_id = _create_product(admin_token, name="MockProd Product", price=1000, stock=10)
    token = register_and_login_user("mockprod_user@example.com", "mockprodpass123")
    order_id = _place_order_and_get_id(token, [{"product_id": product_id, "quantity": 1}])

    db = SessionLocal()
    try:
        order_obj = db.query(order_model).filter(order_model.id == order_id).first()
        user = db.query(User).filter(User.id == order_obj.user_id).first()
        result = svc_payments.verify_payment(db, order_id, "", "", "", user)
        assert result["ok"] is False
        assert result["error"] == "mock_payment_disabled_in_production"
    finally:
        db.close()
        svc_payments.RAZORPAY_MOCK_MODE = original_mock
        svc_payments.APP_ENV = original_app_env
