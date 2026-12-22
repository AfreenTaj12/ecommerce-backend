const API_BASE_URL = "http://127.0.0.1:8000";

const TOKEN_KEY = "shopmind_access_token";
const SESSION_KEY = "shopmind_chat_session";

let cart = [];

const productGrid = document.getElementById("product-grid");
const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const cartItems = document.getElementById("cart-items");
const cartCount = document.getElementById("cart-count");
const cartTotal = document.getElementById("cart-total");
const checkoutButton = document.getElementById("checkout-button");

function getToken() {
    return sessionStorage.getItem(TOKEN_KEY);
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}

function formatPrice(price) {
    const number = Number(price);

    if (!Number.isFinite(number)) {
        return "0";
    }

    return number.toLocaleString("en-IN", {
        maximumFractionDigits: 2
    });
}

function getCategoryIcon(category) {
    const value = String(category || "").toLowerCase();

    if (value.includes("shoe") || value.includes("footwear")) return "👟";
    if (value.includes("cloth") || value.includes("fashion")) return "👕";
    if (value.includes("electronic")) return "🎧";
    if (value.includes("book")) return "📚";
    if (value.includes("beauty")) return "✨";
    if (value.includes("home")) return "🏡";

    return "✦";
}

// SEARCH PRODUCTS

searchForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const query = searchInput.value.trim();

    if (!query) return;

    productGrid.setAttribute("aria-busy", "true");
    productGrid.innerHTML = `
        <div class="empty-state">
            <div class="empty-art">✦</div>
            <h3>Finding your matches...</h3>
            <p>ShopMind is searching for products.</p>
        </div>
    `;

    document.getElementById("results-subtitle").textContent =
        `Searching for "${query}"`;

    try {
        const params = new URLSearchParams({
            query
        });

        const maxPrice = getMaxPrice(query);
        if (maxPrice !== null) {
            params.append("max_price", maxPrice);
        }

        const response = await fetch(
            `${API_BASE_URL}/ai/search?${params.toString()}`
        );

        if (!response.ok) {
            throw new Error(`Search failed (${response.status})`);
        }

        const data = await response.json();

        const products = Array.isArray(data.results)
            ? data.results
            : [];

        displayProducts(products);

        document.getElementById("results-subtitle").textContent =
            `Results for "${query}"`;

        document.getElementById("results-count").textContent =
            `${products.length} ${products.length === 1 ? "MATCH" : "MATCHES"}`;

        document.getElementById("products").scrollIntoView({
            behavior: "smooth",
            block: "start"
        });

    } catch (error) {
        console.error("Product search error:", error);

        productGrid.innerHTML = `
            <div class="empty-state">
                <div class="empty-art">!</div>
                <h3>We couldn't load your products.</h3>
                <p>Please check that your backend is running and try again.</p>
            </div>
        `;

        document.getElementById("results-subtitle").textContent =
            "Something went wrong while searching.";
    } finally {
        productGrid.setAttribute("aria-busy", "false");
    }
});

function getMaxPrice(query) {
    const match = query.match(
        /(?:under|below|less than|up to|upto)\s*₹?\s*([\d,]+(?:\.\d+)?)/i
    );

    if (!match) return null;

    const price = Number(match[1].replace(/,/g, ""));

    return Number.isFinite(price) ? price : null;
}

// DISPLAY PRODUCTS

function displayProducts(products) {
    if (!products.length) {
        productGrid.innerHTML = `
            <div class="empty-state">
                <div class="empty-art">⌕</div>
                <h3>No matching products found.</h3>
                <p>Try another search or adjust your budget.</p>
            </div>
        `;
        return;
    }

    productGrid.innerHTML = products.map((product) => {
        const id = escapeHTML(product.product_id);
        const name = escapeHTML(product.name);
        const category = escapeHTML(product.category || "Product");
        const price = Number(product.price) || 0;
        const icon = getCategoryIcon(product.category);

        return `
            <article class="product-card">
                <div class="product-visual">
                    <span>${icon}</span>
                </div>

                <div class="product-info">
                    <span class="product-category">${category}</span>
                    <h3>${name}</h3>
                    <div class="product-price">₹${formatPrice(price)}</div>

                    <button
                        class="add-cart-button"
                        type="button"
                        data-product-id="${id}"
                    >
                        Add to bag +
                    </button>
                </div>
            </article>
        `;
    }).join("");

    productGrid.querySelectorAll(".add-cart-button").forEach((button) => {
        button.addEventListener("click", () => {
            const product = products.find(
                item => String(item.product_id) === button.dataset.productId
            );

            if (product) {
                addToCart(product);
            }
        });
    });
}

// SHOPPING CART

async function loadCart() {
    const token = getToken();
    if (!token) {
        cart = [];
        return [];
    }

    try {
        const response = await fetch(`${API_BASE_URL}/cart/`, {
            headers: {
                "Authorization": `Bearer ${token}`
            }
        });

        if (!response.ok) {
            cart = [];
            return [];
        }

        const data = await response.json();
        cart = data.items.map(item => ({
            product_id: item.product_id,
            quantity: item.quantity,
            name: item.product_name,
            price: item.product_price,
            _cart_item_id: item.id
        }));

        return cart;
    } catch (error) {
        console.error("Load cart error:", error);
        cart = [];
        return [];
    }
}

function addToCart(product) {
    const token = getToken();

    if (!token) {
        // Fallback: store in memory if not logged in
        cart.push(product);
        updateCart();
        return;
    }

    fetch(`${API_BASE_URL}/cart/add`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({
            product_id: product.product_id,
            quantity: 1
        })
    })
        .then(async (response) => {
            if (!response.ok) {
                const data = await response.json().catch(() => ({}));
                throw new Error(data.detail || "Add to cart failed.");
            }
            return response.json();
        })
        .then((data) => {
            cart = data.items.map(item => ({
                product_id: item.product_id,
                quantity: item.quantity,
                name: item.product_name,
                price: item.product_price,
                _cart_item_id: item.id
            }));
            updateCart();
        })
        .catch((error) => {
            console.error("Add to cart error:", error);
        });

    const button = [...productGrid.querySelectorAll(".add-cart-button")]
        .find(item => item.dataset.productId === String(product.product_id));

    if (button) {
        const originalText = button.textContent;
        button.textContent = "Added ✓";

        setTimeout(() => {
            button.textContent = originalText;
        }, 1000);
    }
}

function removeFromCart(cartItemId) {
    const token = getToken();

    if (!token) {
        cart = cart.filter(item => item._cart_item_id !== cartItemId);
        updateCart();
        return;
    }

    fetch(`${API_BASE_URL}/cart/items/${cartItemId}`, {
        method: "DELETE",
        headers: {
            "Authorization": `Bearer ${token}`
        }
    })
        .then(async (response) => {
            if (!response.ok) {
                throw new Error("Remove from cart failed.");
            }
            return response.json();
        })
        .then((data) => {
            cart = data.items.map(item => ({
                product_id: item.product_id,
                quantity: item.quantity,
                name: item.product_name,
                price: item.product_price,
                _cart_item_id: item.id
            }));
            updateCart();
        })
        .catch((error) => {
            console.error("Remove from cart error:", error);
        });
}

function updateCart() {
    const total = cart.reduce(
        (sum, product) => sum + (Number(product.price) || 0) * (Number(product.quantity) || 1),
        0
    );

    cartCount.textContent = cart.reduce((sum, item) => sum + (Number(item.quantity) || 1), 0);
    cartTotal.textContent = formatPrice(total);

    document.getElementById("cart-summary-count").textContent = cart.reduce((sum, item) => sum + (Number(item.quantity) || 1), 0);

    checkoutButton.disabled = cart.length === 0;

    if (!cart.length) {
        cartItems.innerHTML = `
            <div class="cart-empty">
                <span>♡</span>
                <p>Your bag is waiting for something lovely.</p>
            </div>
        `;
        return;
    }

    cartItems.innerHTML = cart.map((product) => `
        <div class="cart-item">
            <div>
                <h3>${escapeHTML(product.name)}</h3>
                <p>₹${formatPrice(product.price)} x ${product.quantity}</p>
            </div>

            <button
                class="remove-cart-button"
                type="button"
                data-cart-item-id="${product._cart_item_id}"
            >
                Remove
            </button>
        </div>
    `).join("");

    cartItems.querySelectorAll(".remove-cart-button").forEach((button) => {
        button.addEventListener("click", () => {
            removeFromCart(button.dataset.cartItemId);
        });
    });
}

// LOGIN AND LOGOUT

const loginToggle = document.getElementById("login-toggle");
const loginSection = document.getElementById("login-section");
const loginForm = document.getElementById("login-form");

function updateLoginButton() {
    loginToggle.textContent = getToken() ? "Logout" : "Login";
}

loginToggle.addEventListener("click", () => {
    if (getToken()) {
        sessionStorage.removeItem(TOKEN_KEY);
        sessionStorage.removeItem(SESSION_KEY);

        cart = [];
        updateCart();

        updateLoginButton();

        document.getElementById("login-status").textContent =
            "You have been logged out.";

        return;
    }

    loginSection.hidden = !loginSection.hidden;

    if (!loginSection.hidden) {
        loginSection.scrollIntoView({
            behavior: "smooth",
            block: "center"
        });
    }
});

loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    const status = document.getElementById("login-status");

    status.textContent = "Logging in...";

    try {
        const formData = new URLSearchParams();

        formData.append("username", email);
        formData.append("password", password);

        const response = await fetch(`${API_BASE_URL}/auth/login`, {
            method: "POST",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded"
            },
            body: formData
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Login failed.");
        }

        sessionStorage.setItem(TOKEN_KEY, data.access_token);

        status.textContent = "Login successful!";
        loginSection.hidden = true;

        updateLoginButton();

        loginForm.reset();

        loadCart().then(() => {
            updateCart();
        });

        checkAdminRole();

    } catch (error) {
        console.error("Login error:", error);
        status.textContent = error.message;
    }
});

// CHECKOUT IDEMPOTENCY

const CHECKOUT_KEY_STORAGE = "shopmind_checkout_idempotency_key";
const CHECKOUT_HASH_STORAGE = "shopmind_checkout_cart_hash";

function generateUUID() {
    if (window.crypto && window.crypto.randomUUID) {
        return window.crypto.randomUUID();
    }
    // Fallback for older browsers
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
        const r = Math.random() * 16 | 0;
        const v = c === "x" ? r : (r & 0x3 | 0x8);
        return v.toString(16);
    });
}

function getCartFingerprint() {
    return cart
        .map((item) => `${item.product_id}:${item.quantity}`)
        .sort()
        .join("|");
}

function getOrCreateCheckoutKey() {
    const fingerprint = getCartFingerprint();
    const storedKey = sessionStorage.getItem(CHECKOUT_KEY_STORAGE);
    const storedHash = sessionStorage.getItem(CHECKOUT_HASH_STORAGE);

    // Reuse the key only while the cart contents are unchanged so a retry
    // of the same checkout attempt is idempotent.
    if (storedKey && storedHash === fingerprint) {
        return storedKey;
    }

    const key = generateUUID();
    sessionStorage.setItem(CHECKOUT_KEY_STORAGE, key);
    sessionStorage.setItem(CHECKOUT_HASH_STORAGE, fingerprint);
    return key;
}

function clearCheckoutKey() {
    sessionStorage.removeItem(CHECKOUT_KEY_STORAGE);
    sessionStorage.removeItem(CHECKOUT_HASH_STORAGE);
}

// CHECKOUT

let razorpayCheckoutInProgress = false;

checkoutButton.addEventListener("click", async () => {
    // Prevent accidental duplicate payment initiation.
    if (razorpayCheckoutInProgress) return;

    const token = getToken();
    const status = document.getElementById("checkout-status");

    if (!token) {
        status.textContent = "Please log in before checkout.";
        loginSection.hidden = false;

        loginSection.scrollIntoView({
            behavior: "smooth",
            block: "center"
        });

        return;
    }

    // Load fresh cart from backend
    await loadCart();

    if (!cart.length) return;

    razorpayCheckoutInProgress = true;
    checkoutButton.disabled = true;

    status.textContent = "Placing your order...";

    const idempotencyKey = getOrCreateCheckoutKey();

    let orderId = null;

    try {
        // Step 1: Create the internal ShopMind order (existing idempotent flow).
        const orderResponse = await fetch(`${API_BASE_URL}/orders/`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`,
                "Idempotency-Key": idempotencyKey
            },
            body: JSON.stringify({
                items: cart.map(product => ({
                    product_id: product.product_id,
                    quantity: product.quantity
                }))
            })
        });

        const orderData = await orderResponse.json();

        if (!orderResponse.ok) {
            throw new Error(orderData.detail || "Checkout failed.");
        }

        orderId = orderData.id;
        status.textContent = `Order #${orderId} created. Starting payment...`;

        // Step 2: Create (or reuse) a Razorpay order for this internal order.
        const payResponse = await fetch(`${API_BASE_URL}/payments/create/${orderId}`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            }
        });

        const payData = await payResponse.json();

        if (!payResponse.ok) {
            throw new Error(payData.detail || "Payment initiation failed.");
        }

        // Step 3: In mock mode, simulate payment directly without the real Razorpay modal.
        if (payData.is_mock) {
            status.textContent = "Verifying mock payment...";

            try {
                const verifyResponse = await fetch(`${API_BASE_URL}/payments/verify`, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "Authorization": `Bearer ${token}`,
                        "X-Internal-Order-Id": String(orderId)
                    }
                });

                const verifyData = await verifyResponse.json();

                if (!verifyResponse.ok) {
                    throw new Error(verifyData.detail || "Mock payment verification failed.");
                }

                if (verifyData.payment_status === "Paid") {
                    status.textContent = `Payment successful! Order #${orderId} confirmed.`;

                    // Clear cart on backend and frontend after verified payment.
                    try {
                        await fetch(`${API_BASE_URL}/cart/`, {
                            method: "DELETE",
                            headers: {
                                "Authorization": `Bearer ${token}`
                            }
                        });
                    } catch (clearError) {
                        console.error("Clear cart after payment error:", clearError);
                    }

                    cart = [];
                    updateCart();
                    clearCheckoutKey();
                } else {
                    status.textContent = `Payment status: ${verifyData.payment_status}. Order #${orderId} needs review.`;
                }
            } catch (verifyError) {
                console.error("Mock payment verification error:", verifyError);
                status.textContent = `Mock payment verification failed: ${verifyError.message}. Order #${orderId} needs review.`;
            } finally {
                razorpayCheckoutInProgress = false;
                checkoutButton.disabled = cart.length === 0;
            }

            return;
        }

        status.textContent = "Opening Razorpay Checkout...";

        // Step 3: Open Razorpay Checkout with server-provided details.
        const razorpayOptions = {
            key: payData.key_id,
            amount: payData.amount, // in paise
            currency: payData.currency,
            order_id: payData.razorpay_order_id,
            name: "ShopMind AI",
            description: `Order #${orderId}`,
            theme: {
                color: "#7c3aed"
            },
            handler: async (response) => {
                // Razorpay Checkout success callback. Do NOT mark Paid yet.
                status.textContent = "Verifying payment...";

                try {
                    const verifyResponse = await fetch(`${API_BASE_URL}/payments/verify`, {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json",
                            "Authorization": `Bearer ${token}`,
                            "X-Razorpay-Order-Id": response.razorpay_order_id,
                            "X-Razorpay-Payment-Id": response.razorpay_payment_id,
                            "X-Razorpay-Signature": response.razorpay_signature,
                            "X-Internal-Order-Id": String(orderId)
                        }
                    });

                    const verifyData = await verifyResponse.json();

                    if (!verifyResponse.ok) {
                        throw new Error(verifyData.detail || "Payment verification failed.");
                    }

                    if (verifyData.payment_status === "Paid") {
                        status.textContent = `Payment successful! Order #${orderId} confirmed.`;

                        // Clear cart on backend and frontend after verified payment.
                        try {
                            await fetch(`${API_BASE_URL}/cart/`, {
                                method: "DELETE",
                                headers: {
                                    "Authorization": `Bearer ${token}`
                                }
                            });
                        } catch (clearError) {
                            console.error("Clear cart after payment error:", clearError);
                        }

                        cart = [];
                        updateCart();
                        clearCheckoutKey();
                    } else {
                        status.textContent = `Payment status: ${verifyData.payment_status}. Order #${orderId} needs review.`;
                    }
                } catch (verifyError) {
                    console.error("Payment verification error:", verifyError);
                    status.textContent = `Payment received but verification failed: ${verifyError.message}. Order #${orderId} needs review.`;
                } finally {
                    razorpayCheckoutInProgress = false;
                    checkoutButton.disabled = cart.length === 0;
                }
            },
            modal: {
                ondismiss: () => {
                    // User closed Razorpay Checkout without completing payment.
                    status.textContent = "Payment cancelled. Your order is still pending.";
                    razorpayCheckoutInProgress = false;
                    checkoutButton.disabled = cart.length === 0;
                }
            },
            notes: {
                internal_order_id: String(orderId)
            }
        };

        const rzp = new Razorpay(razorpayOptions);
        rzp.open();

    } catch (error) {
        console.error("Checkout error:", error);
        status.textContent = error.message;
        razorpayCheckoutInProgress = false;
        checkoutButton.disabled = cart.length === 0;
    }
});

// AI CHAT ASSISTANT

const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatMessages = document.getElementById("chat-messages");

function addChatMessage(message, type) {
    const element = document.createElement("div");

    element.className = `chat-message ${
        type === "user" ? "user-message" : "assistant-message"
    }`;

    const label = document.createElement("span");
    label.className = "message-label";
    label.textContent = type === "user" ? "YOU" : "SHOPMIND AI";

    const paragraph = document.createElement("p");
    paragraph.textContent = message;

    element.appendChild(label);
    element.appendChild(paragraph);

    chatMessages.appendChild(element);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    return element;
}

chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const query = chatInput.value.trim();

    if (!query) return;

    const token = getToken();

    if (!token) {
        addChatMessage(
            "Please log in first so I can assist you.",
            "assistant"
        );

        return;
    }

    addChatMessage(query, "user");
    chatInput.value = "";
    chatInput.disabled = true;

    const loadingMessage = addChatMessage("Thinking...", "assistant");

    try {
        const params = new URLSearchParams({
            query
        });

        let sessionId = sessionStorage.getItem(SESSION_KEY);

        if (sessionId) {
            params.append("session_id", sessionId);
        }

        const response = await fetch(
            `${API_BASE_URL}/ai/agent?${params.toString()}`,
            {
                method: "GET",
                headers: {
                    "Authorization": `Bearer ${token}`
                }
            }
        );

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Assistant request failed.");
        }

        if (data.session_id) {
            sessionStorage.setItem(SESSION_KEY, data.session_id);
        }

        loadingMessage.querySelector("p").textContent =
            data.answer || "I couldn't generate an answer.";

    } catch (error) {
        console.error("AI assistant error:", error);

        loadingMessage.querySelector("p").textContent =
            error.message;
    } finally {
        chatInput.disabled = false;
        chatInput.focus();
    }
});

// INITIAL PAGE SETUP

updateLoginButton();

if (getToken()) {
    loadCart().then(() => {
        updateCart();
    });
} else {
    updateCart();
}

// MY ORDERS

const ordersSection = document.getElementById("orders");
const ordersLoading = document.getElementById("orders-loading");
const ordersError = document.getElementById("orders-error");
const ordersErrorMessage = document.getElementById("orders-error-message");
const ordersEmpty = document.getElementById("orders-empty");
const ordersList = document.getElementById("orders-list");
const ordersTableBody = document.getElementById("orders-table-body");
const ordersRetry = document.getElementById("orders-retry");

function showOrdersLoading() {
    ordersLoading.hidden = false;
    ordersError.hidden = true;
    ordersEmpty.hidden = true;
    ordersList.hidden = true;
}

function showOrdersError(message) {
    ordersLoading.hidden = true;
    ordersError.hidden = false;
    ordersEmpty.hidden = true;
    ordersList.hidden = true;
    ordersErrorMessage.textContent = message;
}

function showOrdersEmpty() {
    ordersLoading.hidden = true;
    ordersError.hidden = true;
    ordersEmpty.hidden = false;
    ordersList.hidden = true;
}

function showOrdersList(orders) {
    ordersLoading.hidden = true;
    ordersError.hidden = true;
    ordersEmpty.hidden = true;
    ordersList.hidden = false;

    ordersTableBody.innerHTML = orders.map(order => {
        const statusClass = (order.status || "pending").toLowerCase().replace(" ", "-");
        const paymentClass = (order.payment_status || "pending").toLowerCase().replace(" ", "-");
        const items = order.items || [];
        const itemCount = items.length;
        const itemsSummary = items.map(item => `${item.quantity}x ${item.product_name}`).join(", ");
        return `
            <div class="order-row">
                <span class="order-id">#${order.id}</span>
                <span class="order-date">${order.created_at ? new Date(order.created_at).toLocaleDateString() : "—"}</span>
                <span class="order-items" title="${itemsSummary}">${itemCount} item${itemCount !== 1 ? "s" : ""}</span>
                <span class="order-total">₹${formatPrice(order.total_price || 0)}</span>
                <span class="order-status ${statusClass}">${order.status || "Pending"}</span>
                <span class="order-status payment-badge ${paymentClass}">${order.payment_status || "Pending"}</span>
            </div>
        `;
    }).join("");
}

async function fetchOrders() {
    const token = getToken();
    if (!token) {
        showOrdersEmpty();
        return;
    }

    showOrdersLoading();

    try {
        const response = await fetch(`${API_BASE_URL}/orders/`, {
            headers: {
                "Authorization": `Bearer ${token}`
            }
        });

        if (!response.ok) {
            if (response.status === 401) {
                showOrdersError("Please log in to view your orders.");
                return;
            }
            throw new Error(`Failed to load orders (${response.status})`);
        }

        const orders = await response.json();

        if (!orders || orders.length === 0) {
            showOrdersEmpty();
            return;
        }

        showOrdersList(orders);
    } catch (error) {
        console.error("Orders error:", error);
        showOrdersError(error.message || "Something went wrong while loading your orders.");
    }
}

ordersRetry.addEventListener("click", () => {
    fetchOrders();
});

// Navigation: fetch orders when "My Orders" link is clicked
document.querySelectorAll('a[href="#orders"]').forEach((link) => {
    link.addEventListener("click", () => {
        fetchOrders();
    });
});

// Fetch orders on page load if logged in
if (getToken()) {
    fetchOrders();
}

// ADMIN ORDERS

const adminOrdersNav = document.getElementById("admin-orders-nav");
const adminOrdersSection = document.getElementById("admin-orders");
const adminOrdersLoading = document.getElementById("admin-orders-loading");
const adminOrdersError = document.getElementById("admin-orders-error");
const adminOrdersErrorMessage = document.getElementById("admin-orders-error-message");
const adminOrdersEmpty = document.getElementById("admin-orders-empty");
const adminOrdersList = document.getElementById("admin-orders-list");
const adminOrdersTableBody = document.getElementById("admin-orders-table-body");
const adminOrdersRetry = document.getElementById("admin-orders-retry");

const ALLOWED_STATUSES = ["Payment Pending", "Confirmed", "Processing", "Shipped", "Delivered", "Cancelled"];

function showAdminOrdersLoading() {
    adminOrdersSection.hidden = false;
    adminOrdersLoading.hidden = false;
    adminOrdersError.hidden = true;
    adminOrdersEmpty.hidden = true;
    adminOrdersList.hidden = true;
}

function showAdminOrdersError(message) {
    adminOrdersSection.hidden = false;
    adminOrdersLoading.hidden = true;
    adminOrdersError.hidden = false;
    adminOrdersEmpty.hidden = true;
    adminOrdersList.hidden = true;
    adminOrdersErrorMessage.textContent = message;
}

function showAdminOrdersEmpty() {
    adminOrdersSection.hidden = false;
    adminOrdersLoading.hidden = true;
    adminOrdersError.hidden = true;
    adminOrdersEmpty.hidden = false;
    adminOrdersList.hidden = true;
}

function showAdminOrdersList(orders) {
    adminOrdersSection.hidden = false;
    adminOrdersLoading.hidden = true;
    adminOrdersError.hidden = true;
    adminOrdersEmpty.hidden = true;
    adminOrdersList.hidden = false;

    adminOrdersTableBody.innerHTML = orders.map(order => {
        const items = order.items || [];
        const itemsSummary = items.map(item => `${item.quantity}x ${item.product_name}`).join(", ");
        const statusClass = (order.status || "Pending").toLowerCase().replace(" ", "-");
        const paymentClass = (order.payment_status || "Pending").toLowerCase().replace(" ", "-");
        const statusOptions = ALLOWED_STATUSES.map(s => {
            const selected = s === order.status ? "selected" : "";
            return `<option value="${s}" ${selected}>${s}</option>`;
        }).join("");

        return `
            <div class="order-row" data-order-id="${order.id}">
                <span class="order-id">${escapeHTML(order.customer_email)}</span>
                <span class="order-id">#${order.id}</span>
                <span class="order-items" title="${escapeHTML(itemsSummary)}">
                    ${items.map(item => `${item.quantity}x ${item.product_name}`).join(", ")}
                </span>
                <span class="order-total">₹${formatPrice(order.total_price || 0)}</span>
                <span class="order-col orders-col-status">
                    <select class="status-select ${statusClass}" data-order-id="${order.id}">
                        ${statusOptions}
                    </select>
                </span>
                <span class="order-col orders-col-payment">
                    <span class="order-status payment-badge ${paymentClass}">${order.payment_status || "Pending"}</span>
                </span>
            </div>
        `;
    }).join("");

    // Attach event listeners to status dropdowns
    adminOrdersTableBody.querySelectorAll(".status-select").forEach(select => {
        select.addEventListener("change", (event) => {
            updateOrderStatus(order, select);
        });
    });
}

async function fetchAdminOrders() {
    const token = getToken();
    if (!token) {
        showAdminOrdersEmpty();
        return;
    }

    showAdminOrdersLoading();

    try {
        const response = await fetch(`${API_BASE_URL}/orders/admin/orders`, {
            headers: {
                "Authorization": `Bearer ${token}`
            }
        });

        if (response.status === 403) {
            // Not an admin
            showAdminOrdersEmpty();
            return;
        }

        if (!response.ok) {
            if (response.status === 401) {
                showAdminOrdersError("Please log in to access admin orders.");
                return;
            }
            throw new Error(`Failed to load admin orders (${response.status})`);
        }

        const orders = await response.json();

        if (!orders || orders.length === 0) {
            showAdminOrdersEmpty();
            return;
        }

        showAdminOrdersList(orders);
    } catch (error) {
        console.error("Admin orders error:", error);
        showAdminOrdersError(error.message || "Something went wrong while loading admin orders.");
    }
}

async function updateOrderStatus(order, select) {
    const token = getToken();
    if (!token) {
        select.classList.add("status-error");
        select.classList.remove("status-updating");
        return;
    }

    const newStatus = select.value;
    const orderId = order.id;

    select.classList.add("status-updating");

    try {
        const response = await fetch(`${API_BASE_URL}/orders/${orderId}/status`, {
            method: "PATCH",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            },
            body: JSON.stringify({ status: newStatus })
        });

        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.detail || "Failed to update status");
        }

        select.classList.remove("status-updating");
        select.classList.remove("status-error");
        select.classList.add(statusClassOf(newStatus));
    } catch (error) {
        console.error("Status update error:", error);
        select.classList.remove("status-updating");
        select.classList.add("status-error");
        alert(`Failed to update order status: ${error.message}`);
        // Revert select to original status
        select.value = order.status;
    }
}

function statusClassOf(status) {
    return "status-" + (status || "pending").toLowerCase().replace(" ", "-");
}

adminOrdersRetry.addEventListener("click", () => {
    fetchAdminOrders();
});

// Show admin nav link only for admins
async function checkAdminRole() {
    const token = getToken();
    if (!token) {
        adminOrdersNav.hidden = true;
        return;
    }

    try {
        const response = await fetch(`${API_BASE_URL}/users/me`, {
            headers: {
                "Authorization": `Bearer ${token}`
            }
        });

        if (!response.ok) {
            adminOrdersNav.hidden = true;
            return;
        }

        const user = await response.json();
        adminOrdersNav.hidden = !user.is_admin;
        if (user.is_admin && window.location.hash === "#admin-orders") {
            fetchAdminOrders();
        }
    } catch (error) {
        console.error("Admin role check error:", error);
        adminOrdersNav.hidden = true;
    }
}

// Navigation for admin orders
document.querySelectorAll('a[href="#admin-orders"]').forEach((link) => {
    link.addEventListener("click", () => {
        fetchAdminOrders();
    });
});

// Check admin role on page load
if (getToken()) {
    checkAdminRole();
}