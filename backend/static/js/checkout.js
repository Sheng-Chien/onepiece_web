/**
 * 購物車／結帳頁 (checkout.html)。
 *
 * Step 6 of the cart integration plan: this used to read the cart from
 * `localStorage` (via cart.js) and cross-reference a hard-coded
 * products.js array. Now the whole cart (items/quantities/subtotals) is
 * fetched from and mutated through the Django/MySQL backed API:
 *   - GET  /api/cart/          -> current cart contents (replaces localStorage read)
 *   - POST /api/cart/remove/   -> remove one CartItem
 *   - POST /api/checkout/      -> turn the cart into an Order, then empty it
 *
 * `getCsrfToken()` / `.cartAmount` badge handling come from common.js,
 * which is loaded (as a classic, non-module script) before this file.
 *
 * Step 10 originally showed a "#checkoutModal" overlay with the order
 * summary right after POST /api/checkout/. Since integrating ECPay, that
 * POST only creates an "awaiting_payment" Order — it no longer means the
 * sale is final — so handleCheckout() now redirects the browser to the
 * `payment_url` (ECPay's hosted checkout) instead of showing that modal.
 * The actual "success" screen lives at payment/ecpay_return.html, rendered
 * server-side once ECPay's webhook (payment_ecpay_notify) confirms payment.
 *
 * Step 14: an optional "#checkoutEmail" input is rendered alongside the
 * total so a guest can opt in to receiving an order confirmation email
 * (sent server-side by shop/emails.py once the order is marked as paid).
 */

function renderCart(data) {
    const list = document.querySelector(".productsList");
    if (data.items.length === 0) {
        list.innerHTML = "<p class=\"emptyCart\">購物車目前是空的</p>";
    } else {
        list.innerHTML = data.items
            .map(
                (item) => `
    <div class="item_words js-product-row-${item.item_id}">
        <div class="tripwords"><img src="/static/${item.image}" alt="${item.name}"></div>
        <div class="trip_address">
            <div>${item.name}</div>
            <div>單價 $${item.price} × ${item.quantity} = $${item.subtotal}</div>
            <button data-item-id="${item.item_id}" class="delete">刪除</button>
        </div>
    </div>`
            )
            .join("");
    }

    // 保留使用者已經輸入的 email，避免每次刪除商品重新渲染時被清空。
    const previousEmail = document.querySelector("#checkoutEmail");
    const emailValue = previousEmail ? previousEmail.value : "";

    document.querySelector(".finalPrice").innerHTML = `
        <div>訂單總結</div>
        <div>總共${data.total_quantity}樣商品</div>
        <div>金額:$${data.total_amount}</div>
        <div>--------------------</div>
        <div>總額:$${data.total_amount}</div>
        <div class="checkoutEmailRow">
            <label for="checkoutEmail">Email（結帳通知）：</label>
            <input type="email" id="checkoutEmail" placeholder="you@example.com" value="${emailValue}">
        </div>
        <button type="button" id="checkoutBtn"${data.items.length === 0 ? " disabled" : ""}>結帳</button>
    `;

    list.querySelectorAll(".delete").forEach((button) => {
        button.addEventListener("click", () => removeItem(button.dataset.itemId));
    });

    const checkoutBtn = document.querySelector("#checkoutBtn");
    if (checkoutBtn && data.items.length > 0) {
        checkoutBtn.addEventListener("click", handleCheckout);
    }

    document.querySelectorAll(".cartAmount").forEach((el) => {
        el.textContent = data.total_quantity;
    });
}

async function loadCart() {
    try {
        const res = await fetch("/api/cart/", { credentials: "same-origin" });
        const data = await res.json();
        renderCart(data);
    } catch (err) {
        console.error("讀取購物車失敗", err);
    }
}

async function removeItem(itemId) {
    try {
        const res = await fetch("/api/cart/remove/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken(),
            },
            credentials: "same-origin",
            body: JSON.stringify({ item_id: itemId }),
        });
        const data = await res.json();
        renderCart(data);
    } catch (err) {
        console.error("刪除購物車項目失敗", err);
    }
}

async function handleCheckout() {
    if (!confirm("確定要結帳嗎？")) {
        return;
    }
    const emailInput = document.querySelector("#checkoutEmail");
    const email = emailInput ? emailInput.value.trim() : "";

    try {
        const res = await fetch("/api/checkout/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken(),
            },
            credentials: "same-origin",
            body: JSON.stringify({ email }),
        });
        const data = await res.json();
        if (!res.ok) {
            alert(data.error || "結帳失敗，請稍後再試");
            return;
        }
        // 訂單（狀態 awaiting_payment）已經建立、購物車也清空了；
        // 剩下就是把瀏覽器帶去 ECPay 收銀台完成信用卡付款。
        location.href = data.payment_url;
    } catch (err) {
        console.error("結帳失敗", err);
        alert("結帳失敗，請稍後再試");
    }
}

loadCart();
