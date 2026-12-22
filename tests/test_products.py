import os
import requests
import threading
import time

BASE_URL = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = 15


def _get(url, token=None, **kwargs):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    return requests.get(url, headers=headers, **kwargs)


def _post(url, json=None, token=None, **kwargs):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    return requests.post(url, json=json, headers=headers, **kwargs)


def _put(url, json=None, token=None, **kwargs):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    return requests.put(url, json=json, headers=headers, **kwargs)


def _delete(url, token=None, **kwargs):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    return requests.delete(url, headers=headers, **kwargs)


def _unique_email(email: str) -> str:
    """Add a timestamp suffix to avoid conflicts from previous test runs."""
    base, domain = email.rsplit("@", 1)
    return f"{base}_{int(time.time() * 1000)}@{domain}"


def _create_admin_user(email: str, password: str) -> str:
    """Create an admin directly in the test database and return a JWT token."""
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
    """Create a product using the admin API and return its ID."""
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


def register_and_login_user(email="test_order@example.com", password="testpass123"):
    """Register a user and return a JWT access token."""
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
    """Return the current stock of a product."""
    response = requests.get(
        f"{BASE_URL}/products/{product_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert response.status_code == 200
    return response.json()["stock"]


def test_get_products():
    response = requests.get(f"{BASE_URL}/products/")

    assert response.status_code == 200


def test_get_product_not_found():
    response = requests.get(f"{BASE_URL}/products/99999")

    assert response.status_code == 404


def test_create_product_without_auth():

    product_data ={
    "name": "Laptop",
    "description": "Dell laptop",
    "price": 50000,
    "stock": 10,
    "category": "Electronics"
}

    response = requests.post(
        f"{BASE_URL}/products/",
        json=product_data
    )

    assert response.status_code == 401


def test_insufficient_stock_rejected():
    """Ordering more than available stock must return 400 and not create an order."""
    admin_token = _create_admin_user("stock_fail_admin@example.com", "failadmin123")
    product_id = _create_product(
        admin_token, name="Insufficient Stock Test Product", price=500, stock=5
    )

    token = register_and_login_user("stock_fail@example.com", "failpass123")

    # Request 100 units against stock 5.
    response = requests.post(
        f"{BASE_URL}/orders/",
        json={"items": [{"product_id": product_id, "quantity": 100}]},
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )

    assert response.status_code == 400
    assert "Not enough stock" in response.json()["detail"]


def test_successful_order_reduces_stock():
    """A valid order must succeed, create order items, and reduce product stock."""
    admin_token = _create_admin_user("stock_ok_admin@example.com", "okadmin123")
    product_id = _create_product(
        admin_token, name="Stock Ok Test Product", price=2000, stock=10
    )

    token = register_and_login_user("stock_ok@example.com", "okpass123")

    quantity = 2
    stock_before = get_product_stock(token, product_id)

    response = requests.post(
        f"{BASE_URL}/orders/",
        json={"items": [{"product_id": product_id, "quantity": quantity}]},
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )

    assert response.status_code == 200, f"Order failed: {response.text}"
    data = response.json()
    assert data["id"] is not None
    assert data["total_price"] > 0

    # Verify stock was reduced by the ordered quantity
    stock_after = get_product_stock(token, product_id)
    assert stock_after == stock_before - quantity


def test_concurrent_last_item_purchase():
    """Two simultaneous requests for the last item: exactly one must succeed.

    Creates a dedicated product with stock=1, synchronizes two threads with a
    threading.Barrier so both HTTP requests are issued at the same time, and
    verifies that the row-level lock allows exactly one purchase.
    """
    admin_token = _create_admin_user(
        "concurrent_admin@example.com", "adminpass123"
    )
    product_id = _create_product(
        admin_token,
        name="Concurrency Test Product",
        price=1000,
        stock=1,
    )

    token_a = register_and_login_user(
        "concurrent_user_a@example.com", "concurrentpass123"
    )
    token_b = register_and_login_user(
        "concurrent_user_b@example.com", "concurrentpass123"
    )

    barrier = threading.Barrier(2)
    results = []

    def place_order(token):
        try:
            barrier.wait(timeout=10)
            resp = requests.post(
                f"{BASE_URL}/orders/",
                json={"items": [{"product_id": product_id, "quantity": 1}]},
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            results.append(resp.status_code)
        except Exception as exc:
            results.append(str(exc))

    t1 = threading.Thread(target=place_order, args=(token_a,))
    t2 = threading.Thread(target=place_order, args=(token_b,))

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # Exactly one request should get 200 (success), the other 400 (insufficient stock).
    success_count = results.count(200)
    insufficient_count = results.count(400)

    assert success_count == 1, f"Expected 1 success, got {results}"
    assert insufficient_count == 1, f"Expected 1 insufficient-stock, got {results}"

    # Stock should now be 0
    final_stock = get_product_stock(token_a, product_id)
    assert final_stock == 0, f"Expected stock 0, got {final_stock}"


def test_missing_product_rejected():
    """Ordering a non-existent product must return 404."""
    token = register_and_login_user("missing_prod@example.com", "missingpass123")

    response = requests.post(
        f"{BASE_URL}/orders/",
        json={"items": [{"product_id": 999999, "quantity": 1}]},
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_order_rollback_on_insufficient_stock_mixed_items():
    """When one of multiple items has insufficient stock, no order or
    stock deduction should persist for any item."""
    admin_token = _create_admin_user("rollback_admin@example.com", "rollbackadmin123")
    in_stock_id = _create_product(
        admin_token, name="Rollback In-Stock", price=100, stock=100
    )
    low_stock_id = _create_product(
        admin_token, name="Rollback Low-Stock", price=200, stock=1
    )

    token = register_and_login_user("rollback@example.com", "rollbackpass123")

    # Place an order with the low-stock item first and the in-stock item second.
    # The server locks in sorted product ID order, so both items get validated
    # before any deduction. The low-stock item should cause a full rollback.
    response = requests.post(
        f"{BASE_URL}/orders/",
        json={
            "items": [
                {"product_id": low_stock_id, "quantity": 5},
                {"product_id": in_stock_id, "quantity": 1},
            ]
        },
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )

    assert response.status_code == 400
    assert "Not enough stock" in response.json()["detail"]

    # Verify in-stock product was NOT deducted (rollback worked).
    stock_after = get_product_stock(token, in_stock_id)
    assert stock_after == 100, f"Expected stock 100 after rollback, got {stock_after}"

    # Verify no order was created for this user.
    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert orders.status_code == 200
    assert len(orders.json()) == 0, "Rollback left an order behind"


def test_concurrent_orders_different_product_order_no_deadlock():
    """Concurrent orders containing the same products in different sequences
    should not deadlock thanks to sorted lock acquisition."""
    admin_token = _create_admin_user("deadlock_admin@example.com", "deadlockadmin123")
    p1 = _create_product(admin_token, name="Deadlock P1", price=100, stock=100)
    p2 = _create_product(admin_token, name="Deadlock P2", price=200, stock=100)

    token_a = register_and_login_user("deadlock_a@example.com", "deadlockpass123")
    token_b = register_and_login_user("deadlock_b@example.com", "deadlockpass123")

    barrier = threading.Barrier(2)
    results = []

    def order_with_p1_first(token):
        try:
            barrier.wait(timeout=10)
            resp = requests.post(
                f"{BASE_URL}/orders/",
                json={"items": [
                    {"product_id": p1, "quantity": 1},
                    {"product_id": p2, "quantity": 1},
                ]},
                headers={"Authorization": f"Bearer {token}"},
                timeout=15,
            )
            results.append(resp.status_code)
        except Exception as exc:
            results.append(str(exc))

    def order_with_p2_first(token):
        try:
            barrier.wait(timeout=10)
            resp = requests.post(
                f"{BASE_URL}/orders/",
                json={"items": [
                    {"product_id": p2, "quantity": 1},
                    {"product_id": p1, "quantity": 1},
                ]},
                headers={"Authorization": f"Bearer {token}"},
                timeout=15,
            )
            results.append(resp.status_code)
        except Exception as exc:
            results.append(str(exc))

    t1 = threading.Thread(target=order_with_p1_first, args=(token_a,))
    t2 = threading.Thread(target=order_with_p2_first, args=(token_b,))

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # Both should succeed (200) - no deadlock with sorted locking.
    assert results.count(200) == 2, f"Expected both orders to succeed, got {results}"


def test_add_to_cart():
    """Adding a product to cart must succeed and return the cart with the item."""
    admin_token = _create_admin_user("cart_add_admin@example.com", "cartaddadmin123")
    product_id = _create_product(
        admin_token, name="Cart Add Product", price=800, stock=100
    )

    token = register_and_login_user("cart_add@example.com", "cartaddpass123")

    response = requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id, "quantity": 2},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200, f"Add to cart failed: {response.text}"
    data = response.json()
    assert data["user_id"] is not None
    assert len(data["items"]) == 1
    assert data["items"][0]["product_id"] == product_id
    assert data["items"][0]["quantity"] == 2
    assert data["items"][0]["product_name"] == "Cart Add Product"
    assert data["total_price"] == 800 * 2


def test_add_duplicate_product_increases_quantity():
    """Adding the same product twice must increase quantity, not create a duplicate entry."""
    admin_token = _create_admin_user("cart_dup_admin@example.com", "cartdupadmin123")
    product_id = _create_product(
        admin_token, name="Cart Dup Product", price=800, stock=100
    )

    token = register_and_login_user("cart_dup@example.com", "cartduppass123")

    # Add the product twice
    resp1 = requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp1.status_code == 200

    resp2 = requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id, "quantity": 3},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert resp2.status_code == 200

    data = resp2.json()
    assert len(data["items"]) == 1, f"Expected 1 cart item, got {len(data['items'])}"
    assert data["items"][0]["quantity"] == 4, f"Expected quantity 4, got {data['items'][0]['quantity']}"
    assert data["total_price"] == 800 * 4


def test_get_cart_empty():
    """Viewing an empty cart must return an empty items list with total 0."""
    token = register_and_login_user("cart_empty@example.com", "cartemptypass123")

    response = requests.get(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["items"] == []
    assert data["total_price"] == 0


def test_update_cart_item_quantity():
    """Updating a cart item quantity must change the quantity and recalculate total."""
    admin_token = _create_admin_user("cart_update_admin@example.com", "cartupdateadmin123")
    product_id = _create_product(
        admin_token, name="Cart Update Product", price=800, stock=100
    )

    token = register_and_login_user("cart_update@example.com", "cartupdatepass123")

    # Add the product with quantity 1
    requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )

    cart_response = requests.get(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token}"}
    )
    item_id = cart_response.json()["items"][0]["id"]

    # Update quantity to 5
    response = requests.put(
        f"{BASE_URL}/cart/items/{item_id}",
        json={"quantity": 5},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["items"][0]["quantity"] == 5
    assert data["total_price"] == 800 * 5


def test_remove_cart_item():
    """Removing a cart item must remove it from the cart."""
    admin_token = _create_admin_user("cart_remove_admin@example.com", "cartremoveadmin123")
    product_id = _create_product(
        admin_token, name="Cart Remove Product", price=800, stock=100
    )

    token = register_and_login_user("cart_remove@example.com", "cartremovepass123")

    requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )

    cart_response = requests.get(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token}"}
    )
    item_id = cart_response.json()["items"][0]["id"]

    response = requests.delete(
        f"{BASE_URL}/cart/items/{item_id}",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 0
    assert data["total_price"] == 0


def test_clear_cart():
    """Clearing the cart must remove all items."""
    admin_token = _create_admin_user("cart_clear_admin@example.com", "cartclearadmin123")
    product_id_1 = _create_product(
        admin_token, name="Cart Clear Product 1", price=800, stock=100
    )
    product_id_2 = _create_product(
        admin_token, name="Cart Clear Product 2", price=1500, stock=100
    )

    token = register_and_login_user("cart_clear@example.com", "cartclearpass123")

    requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id_1, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )
    requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id_2, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )

    response = requests.delete(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 0
    assert data["total_price"] == 0


def test_add_cart_nonexistent_product():
    """Adding a non-existent product to cart must return 404."""
    token = register_and_login_user("cart_no_product@example.com", "cartnopass123")

    response = requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": 999999, "quantity": 1},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 404


def test_add_cart_zero_quantity_rejected():
    """Adding a product with zero quantity must be rejected."""
    token = register_and_login_user("cart_zero@example.com", "cartzeropass123")

    response = requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": 999999, "quantity": 0},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 422  # Pydantic validation error


def test_cart_user_isolation():
    """One user cannot see or modify another user's cart items."""
    admin_token = _create_admin_user("cart_isolate_admin@example.com", "cartisolateadmin123")
    product_id = _create_product(
        admin_token, name="Cart Isolate Product", price=800, stock=100
    )

    token_a = register_and_login_user("cart_isolate_a@example.com", "isolateapass123")
    token_b = register_and_login_user("cart_isolate_b@example.com", "isolatebpass123")

    # User A adds the product
    requests.post(
        f"{BASE_URL}/cart/add",
        json={"product_id": product_id, "quantity": 1},
        headers={"Authorization": f"Bearer {token_a}"}
    )

    # User B tries to access user A's cart -- should see their own empty cart
    response_b = requests.get(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token_b}"}
    )
    assert response_b.status_code == 200
    assert response_b.json()["items"] == []

    # User B tries to delete user A's cart item
    cart_a = requests.get(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token_a}"}
    )
    item_id = cart_a.json()["items"][0]["id"]

    response = requests.delete(
        f"{BASE_URL}/cart/items/{item_id}",
        headers={"Authorization": f"Bearer {token_b}"}
    )
    assert response.status_code == 404

    # User A's cart should still have the item
    cart_a_again = requests.get(
        f"{BASE_URL}/cart/",
        headers={"Authorization": f"Bearer {token_a}"}
    )
    assert len(cart_a_again.json()["items"]) == 1


def _place_order(token, items, idempotency_key=None):
    """Place an order, optionally with an Idempotency-Key header."""
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return requests.post(
        f"{BASE_URL}/orders/",
        json={"items": items},
        headers=headers,
        timeout=REQUEST_TIMEOUT,
    )


def test_idempotency_same_key_same_items_returns_original_order():
    """Same user + same key + same items must create one order and return it."""
    admin_token = _create_admin_user("idem_admin@example.com", "idemadmin123")
    product_id = _create_product(
        admin_token, name="Idempotency Test Product", price=1000, stock=100
    )
    token = register_and_login_user("idem_user@example.com", "idempass123")

    key = "idem-key-same-items"
    items = [{"product_id": product_id, "quantity": 2}]

    first = _place_order(token, items, idempotency_key=key)
    assert first.status_code == 200, f"First order failed: {first.text}"
    first_id = first.json()["id"]

    second = _place_order(token, items, idempotency_key=key)
    assert second.status_code == 200, f"Second order failed: {second.text}"
    second_id = second.json()["id"]

    # Same order returned, not a duplicate
    assert second_id == first_id, (
        f"Expected same order id {first_id}, got {second_id}"
    )

    # Only one order should exist for this user
    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert orders.status_code == 200
    assert len(orders.json()) == 1, f"Expected 1 order, got {len(orders.json())}"


def test_idempotency_same_key_different_items_returns_409():
    """Same user + same key + different items must return HTTP 409."""
    admin_token = _create_admin_user("idem409_admin@example.com", "idem409admin123")
    p1 = _create_product(admin_token, name="Idem409 P1", price=100, stock=100)
    p2 = _create_product(admin_token, name="Idem409 P2", price=200, stock=100)
    token = register_and_login_user("idem409_user@example.com", "idem409pass123")

    key = "idem-key-different-items"

    first = _place_order(
        token, [{"product_id": p1, "quantity": 1}], idempotency_key=key
    )
    assert first.status_code == 200, f"First order failed: {first.text}"

    second = _place_order(
        token, [{"product_id": p2, "quantity": 1}], idempotency_key=key
    )
    assert second.status_code == 409, (
        f"Expected 409 for different items with same key, got {second.status_code}: {second.text}"
    )


def test_idempotency_concurrent_same_key_creates_one_order():
    """Two simultaneous requests with the same key must create one order."""
    admin_token = _create_admin_user("idemconcurrent_admin@example.com", "idemconcurrentadmin123")
    product_id = _create_product(
        admin_token, name="Idem Concurrent Product", price=1000, stock=100
    )
    token = register_and_login_user("idemconcurrent_user@example.com", "idemconcurrentpass123")

    key = "idem-concurrent-key"
    items = [{"product_id": product_id, "quantity": 1}]

    barrier = threading.Barrier(2)
    results = []

    def place(token_arg):
        try:
            barrier.wait(timeout=10)
            resp = _place_order(token_arg, items, idempotency_key=key)
            results.append(resp.status_code)
        except Exception as exc:
            results.append(str(exc))

    t1 = threading.Thread(target=place, args=(token,))
    t2 = threading.Thread(target=place, args=(token,))

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # Both should succeed (one creates, one returns the original) with 200
    assert results.count(200) == 2, f"Expected both 200, got {results}"
    assert results.count(409) == 0, f"Unexpected 409, got {results}"

    # Only one order should exist
    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert orders.status_code == 200
    assert len(orders.json()) == 1, f"Expected 1 order, got {len(orders.json())}"


def test_idempotency_different_users_same_key_creates_separate_orders():
    """Different users using the same key must create separate orders."""
    admin_token = _create_admin_user("idemuser_admin@example.com", "idemuseradmin123")
    product_id = _create_product(
        admin_token, name="Idem User Product", price=1000, stock=100
    )
    token_a = register_and_login_user("idemuser_a@example.com", "idemuserapass123")
    token_b = register_and_login_user("idemuser_b@example.com", "idemuserbpass123")

    shared_key = "shared-key-across-users"
    items = [{"product_id": product_id, "quantity": 1}]

    first = _place_order(token_a, items, idempotency_key=shared_key)
    assert first.status_code == 200, f"User A order failed: {first.text}"
    first_id = first.json()["id"]

    second = _place_order(token_b, items, idempotency_key=shared_key)
    assert second.status_code == 200, f"User B order failed: {second.text}"
    second_id = second.json()["id"]

    # Separate orders for different users
    assert first_id != second_id, "Different users should get different order ids"

    # Each user should see exactly one order
    orders_a = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token_a}"},
        timeout=REQUEST_TIMEOUT,
    )
    orders_b = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token_b}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert len(orders_a.json()) == 1
    assert len(orders_b.json()) == 1


def test_idempotency_without_key_still_creates_order():
    """Checkout without an Idempotency-Key header still works (backward compat)."""
    admin_token = _create_admin_user("idemno_admin@example.com", "idemnoadmin123")
    product_id = _create_product(
        admin_token, name="Idem No Key Product", price=500, stock=10
    )
    token = register_and_login_user("idemno_user@example.com", "idemnopass123")

    response = _place_order(
        token, [{"product_id": product_id, "quantity": 1}]
    )
    assert response.status_code == 200, f"Order without key failed: {response.text}"
    assert response.json()["id"] is not None


def test_idempotency_no_key_allows_multiple_orders():
    """Without a key, the same user can create multiple orders (no dedup)."""
    admin_token = _create_admin_user("idemmulti_admin@example.com", "idemmultiaadmin123")
    product_id = _create_product(
        admin_token, name="Idem Multi Product", price=500, stock=100
    )
    token = register_and_login_user("idemmulti_user@example.com", "idemmultipass123")

    items = [{"product_id": product_id, "quantity": 1}]

    first = _place_order(token, items)
    assert first.status_code == 200
    second = _place_order(token, items)
    assert second.status_code == 200
    assert first.json()["id"] != second.json()["id"], "No key should not deduplicate"

    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert len(orders.json()) == 2


# ---------------------------------------------------------------------------
# STAGE 3 — STOCK RESERVATIONS & ORDER LIFECYCLE
# ---------------------------------------------------------------------------

def _db():
    from database import SessionLocal
    return SessionLocal()


def _get_reservations(order_id):
    from models import StockReservation
    db = _db()
    try:
        return db.query(StockReservation).filter(
            StockReservation.order_id == order_id
        ).all()
    finally:
        db.close()


def _force_expire_active_reservations():
    """Simulate time passing by moving all active reservation expiry into the
    past. The test process and the server share the isolated test database."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import update
    from models import StockReservation
    db = _db()
    try:
        db.execute(
            update(StockReservation)
            .where(StockReservation.status == "active")
            .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
        db.commit()
    finally:
        db.close()


def _place_order_and_get_id(token, items, idempotency_key=None):
    resp = _place_order(token, items, idempotency_key=idempotency_key)
    assert resp.status_code == 200, f"Order failed: {resp.text}"
    return resp.json()["id"]


def test_reservation_created_and_stock_reduced():
    """Checkout creates an active reservation, reduces stock, and sets
    payment Pending / fulfilment Payment Pending."""
    admin_token = _create_admin_user("res_admin@example.com", "resadmin123")
    product_id = _create_product(
        admin_token, name="Reservation Test Product", price=1000, stock=10
    )
    token = register_and_login_user("res_user@example.com", "respass123")

    response = _place_order(token, [{"product_id": product_id, "quantity": 2}])
    assert response.status_code == 200, f"Order failed: {response.text}"
    data = response.json()
    order_id = data["id"]

    # Available stock reduced by the ordered quantity.
    assert get_product_stock(token, product_id) == 8

    # Order reflects payment Pending and fulfilment Payment Pending.
    assert data["payment_status"] == "Pending"
    assert data["status"] == "Payment Pending"

    # Exactly one active reservation for the order/product with qty 2.
    reservations = _get_reservations(order_id)
    assert len(reservations) == 1, f"Expected 1 reservation, got {len(reservations)}"
    res = reservations[0]
    assert res.product_id == product_id
    assert res.reserved_quantity == 2
    assert res.status == "active"
    assert res.expires_at is not None


def test_insufficient_stock_creates_no_reservation():
    """Insufficient stock rejects the order and creates no reservation."""
    admin_token = _create_admin_user("resfail_admin@example.com", "resfailadmin123")
    product_id = _create_product(
        admin_token, name="Reservation Fail Product", price=500, stock=3
    )
    token = register_and_login_user("resfail_user@example.com", "resfailpass123")

    response = _place_order(token, [{"product_id": product_id, "quantity": 5}])
    assert response.status_code == 400
    assert get_product_stock(token, product_id) == 3  # stock untouched

    # No order was created, so no reservations either.
    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert len(orders.json()) == 0


def test_expired_reservation_restores_stock_and_cancels_order():
    """Expired active reservations restore stock and cancel the unpaid order."""
    admin_token = _create_admin_user("resexp_admin@example.com", "resexpadmin123")
    product_id = _create_product(
        admin_token, name="Expiry Product", price=1000, stock=10
    )
    token = register_and_login_user("resexp_user@example.com", "resexppass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 3}]
    )
    assert get_product_stock(token, product_id) == 7

    _force_expire_active_reservations()

    admin = _create_admin_user("resexp_admin2@example.com", "resexpadmin2123")
    resp = requests.post(
        f"{BASE_URL}/orders/admin/expire-reservations",
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert resp.status_code == 200, f"Expiry failed: {resp.text}"
    assert resp.json()["released"] >= 1

    # Stock restored to original.
    assert get_product_stock(token, product_id) == 10

    # Order cancelled, reservation expired.
    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    order = next(o for o in orders.json() if o["id"] == order_id)
    assert order["status"] == "Cancelled"

    reservations = _get_reservations(order_id)
    assert all(r.status in ("expired", "released") for r in reservations)
    assert not any(r.status == "active" for r in reservations)


def test_payment_failure_restores_stock():
    """Payment failure marks payment Failed, releases reservations, cancels
    the order, and restores stock."""
    admin_token = _create_admin_user("resfail2_admin@example.com", "resfail2admin123")
    product_id = _create_product(
        admin_token, name="PayFail Product", price=1000, stock=10
    )
    token = register_and_login_user("resfail2_user@example.com", "resfail2pass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == 8

    admin = _create_admin_user("resfail2_admin2@example.com", "resfail2admin2123")
    resp = requests.post(
        f"{BASE_URL}/orders/admin/{order_id}/fail-payment",
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert resp.status_code == 200, f"Fail payment failed: {resp.text}"

    assert get_product_stock(token, product_id) == 10  # restored

    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    order = next(o for o in orders.json() if o["id"] == order_id)
    assert order["payment_status"] == "Failed"
    assert order["status"] == "Cancelled"

    reservations = _get_reservations(order_id)
    assert all(r.status in ("released", "expired") for r in reservations)


def test_payment_success_confirms_reservation_without_restoring_stock():
    """Payment success marks Paid, confirms reservations (no stock restore),
    and moves the order to Confirmed."""
    admin_token = _create_admin_user("resok_admin@example.com", "resokadmin123")
    product_id = _create_product(
        admin_token, name="PayOk Product", price=1000, stock=10
    )
    token = register_and_login_user("resok_user@example.com", "resokpass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == 8

    admin = _create_admin_user("resok_admin2@example.com", "resokadmin2123")
    resp = requests.post(
        f"{BASE_URL}/orders/admin/{order_id}/confirm-payment",
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert resp.status_code == 200, f"Confirm payment failed: {resp.text}"

    # Stock NOT restored (still deducted/confirmed).
    assert get_product_stock(token, product_id) == 8

    orders = requests.get(
        f"{BASE_URL}/orders/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
    )
    order = next(o for o in orders.json() if o["id"] == order_id)
    assert order["payment_status"] == "Paid"
    assert order["status"] == "Confirmed"

    reservations = _get_reservations(order_id)
    assert all(r.status == "confirmed" for r in reservations)


def test_duplicate_release_does_not_restore_stock_twice():
    """Releasing (or failing) the same order twice restores stock only once."""
    admin_token = _create_admin_user("resdup_admin@example.com", "resdupadmin123")
    product_id = _create_product(
        admin_token, name="Dup Release Product", price=1000, stock=10
    )
    token = register_and_login_user("resdup_user@example.com", "resduppass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == 8

    admin = _create_admin_user("resdup_admin2@example.com", "resdupadmin2123")

    # First release via fail-payment.
    r1 = requests.post(
        f"{BASE_URL}/orders/admin/{order_id}/fail-payment",
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert r1.status_code == 200
    assert get_product_stock(token, product_id) == 10

    # Second release via fail-payment again (idempotent).
    r2 = requests.post(
        f"{BASE_URL}/orders/admin/{order_id}/fail-payment",
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert r2.status_code == 200
    # Stock still 10, not 12.
    assert get_product_stock(token, product_id) == 10, (
        f"Stock double-restored: expected 10, got {get_product_stock(token, product_id)}"
    )


def test_admin_cancellation_restores_stock_exactly_once():
    """Admin cancelling an unpaid order restores stock once; cancelling again
    does not restore again."""
    admin_token = _create_admin_user("rescan_admin@example.com", "rescanadmin123")
    product_id = _create_product(
        admin_token, name="Cancel Product", price=1000, stock=10
    )
    token = register_and_login_user("rescan_user@example.com", "rescanpass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == 8

    admin = _create_admin_user("rescan_admin2@example.com", "rescanadmin2123")

    r1 = requests.patch(
        f"{BASE_URL}/orders/{order_id}/status",
        json={"status": "Cancelled"},
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert r1.status_code == 200, f"Cancel failed: {r1.text}"
    assert get_product_stock(token, product_id) == 10

    r2 = requests.patch(
        f"{BASE_URL}/orders/{order_id}/status",
        json={"status": "Cancelled"},
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert r2.status_code == 200
    assert get_product_stock(token, product_id) == 10, (
        f"Stock double-restored on re-cancel: expected 10, got {get_product_stock(token, product_id)}"
    )


def test_paid_order_cannot_use_unpaid_release_path():
    """A paid order cancelled via admin must NOT restore stock (unpaid release
    path is skipped for paid orders)."""
    admin_token = _create_admin_user("respaid_admin@example.com", "respaidadmin123")
    product_id = _create_product(
        admin_token, name="Paid Cancel Product", price=1000, stock=10
    )
    token = register_and_login_user("respaid_user@example.com", "respaidpass123")

    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == 8

    admin = _create_admin_user("respaid_admin2@example.com", "respaidadmin2123")

    # Confirm payment first -> Paid/Confirmed, stock stays 8.
    r1 = requests.post(
        f"{BASE_URL}/orders/admin/{order_id}/confirm-payment",
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert r1.status_code == 200
    assert get_product_stock(token, product_id) == 8

    # Now try to cancel via the unpaid release path -> must not restore stock.
    r2 = requests.patch(
        f"{BASE_URL}/orders/{order_id}/status",
        json={"status": "Cancelled"},
        headers={"Authorization": f"Bearer {admin}"},
        timeout=REQUEST_TIMEOUT,
    )
    assert r2.status_code == 200
    assert get_product_stock(token, product_id) == 8, (
        "Paid order cancellation restored stock via the unpaid path"
    )

    reservations = _get_reservations(order_id)
    assert not any(r.status == "released" for r in reservations), (
        "Paid order reservations were released/restored"
    )


def test_concurrent_expiry_and_payment_confirmation_safe():
    """Simultaneous expiry and payment confirmation must restore stock at most
    once (final stock is either original-deducted or restored, never double)."""
    admin_token = _create_admin_user("rescon_admin@example.com", "resconadmin123")
    product_id = _create_product(
        admin_token, name="Concurrent Exp Product", price=1000, stock=10
    )
    token = register_and_login_user("rescon_user@example.com", "resconpass123")

    original_stock = get_product_stock(token, product_id)  # 10
    order_id = _place_order_and_get_id(
        token, [{"product_id": product_id, "quantity": 2}]
    )
    assert get_product_stock(token, product_id) == original_stock - 2  # 8

    _force_expire_active_reservations()

    admin = _create_admin_user("rescon_admin2@example.com", "resconadmin2123")

    barrier = threading.Barrier(2)
    results = []

    def run_expire():
        try:
            barrier.wait(timeout=10)
            r = requests.post(
                f"{BASE_URL}/orders/admin/expire-reservations",
                headers={"Authorization": f"Bearer {admin}"},
                timeout=REQUEST_TIMEOUT,
            )
            results.append(("expire", r.status_code))
        except Exception as exc:
            results.append(("expire", str(exc)))

    def run_confirm():
        try:
            barrier.wait(timeout=10)
            r = requests.post(
                f"{BASE_URL}/orders/admin/{order_id}/confirm-payment",
                headers={"Authorization": f"Bearer {admin}"},
                timeout=REQUEST_TIMEOUT,
            )
            results.append(("confirm", r.status_code))
        except Exception as exc:
            results.append(("confirm", str(exc)))

    t1 = threading.Thread(target=run_expire)
    t2 = threading.Thread(target=run_confirm)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    final_stock = get_product_stock(token, product_id)
    # Either the deduction stands (8) or it was restored once (10), but never
    # double-restored (12) or otherwise corrupted.
    assert final_stock in (original_stock - 2, original_stock), (
        f"Unexpected final stock {final_stock}, expected {original_stock - 2} or {original_stock}"
    )

    reservations = _get_reservations(order_id)
    assert all(r.status != "active" for r in reservations), (
        "Some reservations remain active after concurrent expiry/confirm"
    )


# ---------------------------------------------------------------------------
# AI SEARCH VALIDATION — optional max_price filter
# ---------------------------------------------------------------------------

def test_ai_search_without_price_filter():
    """GET /ai/search without max_price must return 200 (no 422)."""
    response = requests.get(
        f"{BASE_URL}/ai/search?query=shoes",
        timeout=REQUEST_TIMEOUT,
    )
    assert response.status_code == 200, f"Search without price filter failed: {response.text}"
    data = response.json()
    assert data["search_query"] == "shoes"
    assert data["max_price"] is None
    assert "results" in data


def test_ai_search_with_price_filter():
    """GET /ai/search with a valid max_price must return 200."""
    response = requests.get(
        f"{BASE_URL}/ai/search?query=shoes&max_price=1000",
        timeout=REQUEST_TIMEOUT,
    )
    assert response.status_code == 200, f"Search with price filter failed: {response.text}"
    data = response.json()
    assert data["search_query"] == "shoes"
    assert data["max_price"] == 1000
    assert "results" in data