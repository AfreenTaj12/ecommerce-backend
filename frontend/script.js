
// =============================================
// SHOPMIND AI - FRONTEND JAVASCRIPT
// =============================================

// Backend address
const API_BASE_URL = "http://127.0.0.1:8000";


// =============================================
// 1. GET HTML ELEMENTS
// =============================================

// Product search
const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const productGrid = document.getElementById("product-grid");

// Chatbot
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatMessages = document.getElementById("chat-messages");


// =============================================
// SHOPPING CART ELEMENTS
// =============================================

const cartItemsContainer = document.getElementById("cart-items");
const cartCount = document.getElementById("cart-count");
const cartTotal = document.getElementById("cart-total");
const checkoutButton = document.getElementById("checkout-button");
const checkoutStatus = document.getElementById("checkout-status");

// Store cart items in browser memory
let cart = [];

// Login
const loginToggleButton = document.getElementById("login-toggle");
const loginSection = document.getElementById("login-section");
const loginForm = document.getElementById("login-form");
const loginEmail = document.getElementById("login-email");
const loginPassword = document.getElementById("login-password");
const loginStatus = document.getElementById("login-status");


// =============================================
// 2. HELPER FUNCTION
// =============================================

// Escape HTML special characters before displaying text
function escapeHTML(value) {

    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);

}


// =============================================
// 3. PRODUCT SEARCH
// =============================================

// Display products returned by FastAPI
function displayProducts(products = []) {

    if (!Array.isArray(products) || products.length === 0) {

        productGrid.innerHTML = `
            <div class="empty-state">
                <h3>No matching products found</h3>
                <p>Try another search.</p>
            </div>
        `;

        return;
    }

    productGrid.innerHTML = products.map(product => {

        return `
            <article class="product-card">

                <div class="product-category">
                    ${escapeHTML(product.category || "Product")}
                </div>

                <h3>${escapeHTML(product.name || "Product")}</h3>

                <p>Product ID: ${escapeHTML(product.product_id)}</p>

                <div class="product-price">
                    ₹${Number(product.price).toLocaleString("en-IN")}
                </div>

                <button
    class="add-to-cart-button"
    data-product-id="${Number(product.product_id)}"
    data-product-name="${escapeHTML(product.name)}"
    data-product-price="${Number(product.price)}"
>
    Add to Cart
</button>

            </article>
        `;

    }).join("");

}

// =============================================
// ADD PRODUCTS TO CART
// =============================================

productGrid.addEventListener("click", function(event) {

    if (!event.target.classList.contains("add-to-cart-button")) {
        return;
    }

    const button = event.target;

    const productId = Number(button.dataset.productId);
    const productName = button.dataset.productName;
    const productPrice = Number(button.dataset.productPrice);

    // Check whether product already exists in cart
    const existingItem = cart.find(
        item => item.product_id === productId
    );

    if (existingItem) {
        existingItem.quantity += 1;
    } else {
        cart.push({
            product_id: productId,
            name: productName,
            price: productPrice,
            quantity: 1
        });
    }

    renderCart();

    button.textContent = "Added!";
});

// =============================================
// REMOVE PRODUCTS FROM CART
// =============================================

cartItemsContainer.addEventListener("click", function(event) {

    if (!event.target.classList.contains("remove-cart-item")) {
        return;
    }

    const productId = Number(
        event.target.dataset.productId
    );

    cart = cart.filter(
        item => item.product_id !== productId
    );

    renderCart();

});

// =============================================
// CHECKOUT AND CREATE REAL ORDER
// =============================================

checkoutButton.addEventListener("click", async function() {

    const token = sessionStorage.getItem(
        "shopmind_access_token"
    );

    if (!token) {
        checkoutStatus.textContent = "Please log in before checkout.";
        return;
    }

    if (cart.length === 0) {
        checkoutStatus.textContent = "Your cart is empty.";
        return;
    }

    const confirmed = window.confirm(
        "Are you sure you want to place this order?"
    );

    if (!confirmed) {
        return;
    }

    checkoutButton.disabled = true;
    checkoutButton.textContent = "Placing order...";
    checkoutStatus.textContent = "Processing your order...";

    try {

        // Prepare data in the format expected by FastAPI
        const orderData = {
            items: cart.map(item => ({
                product_id: item.product_id,
                quantity: item.quantity
            }))
        };

        // Send order to backend
        const response = await fetch(
            `${API_BASE_URL}/orders/`,
            {
                method: "POST",

                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`
                },

                body: JSON.stringify(orderData)
            }
        );

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.detail || "Unable to place your order."
            );
        }

        // Clear cart only after successful order creation
        cart = [];
        renderCart();

        checkoutStatus.textContent =
            `Order placed successfully! Order ID: ${data.id}. Total: ₹${Number(data.total_price).toLocaleString("en-IN")}. Status: ${data.status}.`;

    } catch (error) {

        console.error("Checkout error:", error);

        checkoutStatus.textContent = error.message;

    } finally {

        checkoutButton.textContent = "Proceed to Checkout";
        checkoutButton.disabled = cart.length === 0;

    }

});
// =============================================
// DISPLAY CART ITEMS
// =============================================

function renderCart() {

    // Calculate total number of items
    const totalItems = cart.reduce(
        (sum, item) => sum + item.quantity,
        0
    );

    cartCount.textContent = totalItems;

    // Show empty cart message
    if (cart.length === 0) {

        cartItemsContainer.innerHTML = "<p>Your cart is empty.</p>";

        cartTotal.textContent = "0";

        checkoutButton.disabled = true;

        return;
    }

    // Display cart products
    cartItemsContainer.innerHTML = cart.map(item => `
        <div class="cart-item">

            <div>
                <h3>${escapeHTML(item.name)}</h3>

                <p>
                    ₹${item.price.toLocaleString("en-IN")}
                    × ${item.quantity}
                </p>
            </div>

            <button
                class="remove-cart-item"
                data-product-id="${item.product_id}"
                type="button"
            >
                Remove
            </button>

        </div>
    `).join("");

    // Calculate total price
    const total = cart.reduce(
        (sum, item) => sum + item.price * item.quantity,
        0
    );

    cartTotal.textContent = total.toLocaleString("en-IN");

    checkoutButton.disabled = false;

}
// Handle product search
searchForm.addEventListener("submit", async function(event) {

    event.preventDefault();

    const query = searchInput.value.trim();

    if (!query) {
        return;
    }

    productGrid.innerHTML = `
        <div class="empty-state">
            <h3>Finding products for you...</h3>
            <p>Please wait while ShopMind AI searches.</p>
        </div>
    `;

    const searchButton = searchForm.querySelector("button");

    searchButton.disabled = true;
    searchButton.textContent = "Searching...";

    try {

        // Create product search API URL
        const url = new URL("/ai/search", API_BASE_URL);

        url.searchParams.set("query", query);

        // Extract customer's budget
        const budgetMatch = query.match(
            /(?:under|below|less than|up to|upto)\s*₹?\s*([\d,]+)/i
        );

        if (budgetMatch) {

            const maxPrice = Number(
                budgetMatch[1].replace(/,/g, "")
            );

            if (Number.isFinite(maxPrice)) {
                url.searchParams.set("max_price", maxPrice);
            }

        }

        // Send request to backend
        const response = await fetch(url);

        const data = await response.json();

        if (!response.ok) {

            throw new Error(
                data.detail || "Product search failed."
            );

        }

        // Display returned products
        displayProducts(data.results || []);

    } catch (error) {

        console.error("Product search error:", error);

        productGrid.innerHTML = `
            <div class="empty-state">
                <h3>Unable to search products</h3>
                <p>${escapeHTML(error.message)}</p>
                <p>Please check whether the backend is running.</p>
            </div>
        `;

    } finally {

        searchButton.disabled = false;
        searchButton.textContent = "Search";

    }

});


// =============================================
// 4. LOGIN AND LOGOUT
// =============================================

// Update navigation based on login status
function updateLoginUI() {

    const token = sessionStorage.getItem(
        "shopmind_access_token"
    );

    const isLoggedIn = Boolean(token);

    if (isLoggedIn) {

        loginToggleButton.textContent = "Logout";
        loginSection.hidden = true;

    } else {

        loginToggleButton.textContent = "Login";

    }

}


// Login button click
loginToggleButton.addEventListener("click", function() {

    const token = sessionStorage.getItem(
        "shopmind_access_token"
    );

    // Logout
    if (token) {

        sessionStorage.removeItem("shopmind_access_token");
        sessionStorage.removeItem("shopmind_chat_session_id");

        loginSection.hidden = true;
        loginStatus.textContent = "You have been logged out.";

        updateLoginUI();

        addChatMessage(
            "You have been logged out. Please log in to continue chatting.",
            "assistant-message"
        );

    }

    // Open login form
    else {

        loginSection.hidden = !loginSection.hidden;

        if (!loginSection.hidden) {
            loginStatus.textContent = "";
            loginEmail.focus();
        }

    }

});


// Handle login
loginForm.addEventListener("submit", async function(event) {

    event.preventDefault();

    const email = loginEmail.value.trim();
    const password = loginPassword.value;

    const submitButton = loginForm.querySelector("button");

    submitButton.disabled = true;
    submitButton.textContent = "Logging in...";

    loginStatus.textContent = "Checking your details...";

    try {

        // FastAPI expects form data, not JSON
        const formData = new URLSearchParams();

        formData.append("username", email);
        formData.append("password", password);

        const response = await fetch(
            `${API_BASE_URL}/auth/login`,
            {
                method: "POST",

                headers: {
                    "Content-Type": "application/x-www-form-urlencoded"
                },

                body: formData
            }
        );

        const data = await response.json();

        if (!response.ok) {

            throw new Error(
                data.detail || "Login failed."
            );

        }

        if (!data.access_token) {

            throw new Error(
                "The server did not return an access token."
            );

        }

        // Save JWT token for this browser session
        sessionStorage.setItem(
            "shopmind_access_token",
            data.access_token
        );

        // Create a fresh chat session
        sessionStorage.removeItem("shopmind_chat_session_id");

        loginPassword.value = "";

        loginStatus.textContent =
            "Login successful! Welcome to ShopMind AI.";

        updateLoginUI();

    } catch (error) {

        console.error("Login error:", error);

        loginStatus.textContent = error.message;

    } finally {

        submitButton.disabled = false;
        submitButton.textContent = "Login";

    }

});


// =============================================
// 5. CHATBOT MESSAGE DISPLAY
// =============================================

// Display messages in the chatbot
function addChatMessage(message, sender) {

    const messageDiv = document.createElement("div");

    messageDiv.className = `chat-message ${sender}`;

    const label = document.createElement("span");

    label.className = "message-label";

    label.textContent =
        sender === "user-message" ? "You" : "ShopMind AI";

    const paragraph = document.createElement("p");

    paragraph.textContent = message;

    messageDiv.appendChild(label);
    messageDiv.appendChild(paragraph);

    chatMessages.appendChild(messageDiv);

    chatMessages.scrollTop = chatMessages.scrollHeight;

}


// =============================================
// 6. CHAT SESSION MANAGEMENT
// =============================================

function getChatSessionId() {

    let sessionId = sessionStorage.getItem(
        "shopmind_chat_session_id"
    );

    if (!sessionId) {

        sessionId = crypto.randomUUID().replace(/-/g, "");

        sessionStorage.setItem(
            "shopmind_chat_session_id",
            sessionId
        );

    }

    return sessionId;

}


// =============================================
// 7. CONNECT CHATBOT TO LANGGRAPH AI AGENT
// =============================================

chatForm.addEventListener("submit", async function(event) {

    event.preventDefault();

    const query = chatInput.value.trim();

    if (!query) {
        return;
    }

    // Check login status
    const token = sessionStorage.getItem(
        "shopmind_access_token"
    );

    if (!token) {

        addChatMessage(
            "Please log in before chatting with ShopMind AI.",
            "assistant-message"
        );

        loginSection.hidden = false;
        loginStatus.textContent = "Please log in to use the AI assistant.";

        return;
    }

    // Display customer's message
    addChatMessage(query, "user-message");

    chatInput.value = "";

    const sendButton = chatForm.querySelector("button");

    sendButton.disabled = true;
    sendButton.textContent = "Thinking...";

    try {

        // Create authenticated AI agent URL
        const url = new URL(
            "/ai/agent",
            API_BASE_URL
        );

        url.searchParams.set("query", query);

        url.searchParams.set(
            "session_id",
            getChatSessionId()
        );

        // Send request with JWT authentication
        const response = await fetch(url, {

            method: "GET",

            headers: {
                "Authorization": `Bearer ${token}`
            }

        });

        const data = await response.json();

        // Handle API errors
        if (!response.ok) {

            if (response.status === 401) {

                sessionStorage.removeItem(
                    "shopmind_access_token"
                );

                sessionStorage.removeItem(
                    "shopmind_chat_session_id"
                );

                updateLoginUI();

                throw new Error(
                    "Your login session has expired. Please log in again."
                );

            }

            throw new Error(
                data.detail || "Unable to contact ShopMind AI."
            );

        }

        // Display AI-generated answer
        if (
            typeof data.answer === "string" &&
            data.answer.trim()
        ) {

            addChatMessage(
                data.answer,
                "assistant-message"
            );

        } else {

            throw new Error(
                "ShopMind AI returned an empty response."
            );

        }

    } catch (error) {

        console.error("AI chatbot error:", error);

        addChatMessage(
            error.message,
            "assistant-message"
        );

    } finally {

        sendButton.disabled = false;
        sendButton.textContent = "Send";

        chatInput.focus();

    }

});


// =============================================
// 8. INITIALIZE APPLICATION
// =============================================

updateLoginUI();

