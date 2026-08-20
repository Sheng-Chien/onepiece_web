/**
 * 商店頁 (shop.html) 商品清單 + 加入購物車。
 *
 * Step 6 of the cart integration plan: this used to import a hard-coded
 * `cards` array from products.js and keep the cart in `localStorage`
 * (via cart.js). Both are gone now — everything comes from the Django/
 * MySQL backed API instead:
 *   - GET  /api/products/   -> product list (replaces products.js)
 *   - POST /api/cart/add/   -> add one product to the session's Cart
 *
 * `getCsrfToken()` / `.cartAmount` badge handling come from common.js,
 * which is loaded (as a classic, non-module script) before this file.
 */

function renderProducts(products) {
    const container = document.querySelector(".productsContainer");
    container.innerHTML = products
        .map(
            (product) => `
    <div class="products">
        <img src="/static/${product.image}" alt="${product.name}">
        <h3 class="product-name"><strong>${product.name}</strong></h3>
        <div class="oneContent">
            <p class="product-price"><strong>$${product.price}</strong></p>
            <img
                data-product-id="${product.id}"
                class="addCart"
                src="/static/img/去背購物車.png" alt="購物車">
        </div>
    </div>`
        )
        .join("");

    container.querySelectorAll(".addCart").forEach((button) => {
        button.addEventListener("click", (e) => {
            e.preventDefault();
            addToCart(button.dataset.productId);
        });
    });
}

async function loadProducts() {
    try {
        const res = await fetch("/api/products/", { credentials: "same-origin" });
        const data = await res.json();
        renderProducts(data.products);
    } catch (err) {
        console.error("讀取商品列表失敗", err);
    }
}

async function addToCart(productId) {
    try {
        const res = await fetch("/api/cart/add/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken(),
            },
            credentials: "same-origin",
            body: JSON.stringify({ product_id: productId, quantity: 1 }),
        });
        const data = await res.json();
        if (!res.ok) {
            alert(data.error || "加入購物車失敗，請稍後再試");
            return;
        }
        document.querySelectorAll(".cartAmount").forEach((el) => {
            el.textContent = data.total_quantity;
        });
    } catch (err) {
        console.error("加入購物車失敗", err);
        alert("加入購物車失敗，請稍後再試");
    }
}

loadProducts();
