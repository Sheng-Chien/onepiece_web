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
 * Step 10: on successful checkout, show the "#checkoutModal" overlay
 * (markup lives in checkout.html) with the order summary instead of a
 * plain `alert()`.
 *
 * Step 14: an optional "#checkoutEmail" input is rendered alongside the
 * total so a guest can opt in to receiving an order confirmation email
 * (sent server-side by shop/emails.py once the order is created).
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
            <label for="checkoutEmail">Email（結帳通知，可留空）：</label>
            <input type="email" id="checkoutEmail" placeholder="you@example.com" value="${emailValue}">
        </div>
        <div id="checkoutBtn" role="button">結帳</div>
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
        showCheckoutModal(data);
    } catch (err) {
        console.error("結帳失敗", err);
        alert("結帳失敗，請稍後再試");
    }
}

/** 用結帳 API 回傳的 order_id/items/total_amount 填滿並顯示「結帳完成」彈跳視窗。 */
function showCheckoutModal(data) {
    document.querySelector("#modalOrderId").textContent = data.order_id;
    document.querySelector("#modalTotal").textContent = data.total_amount;
    document.querySelector("#modalItemList").innerHTML = data.items
        .map((item) => `<li>${item.name} x ${item.quantity} = $${item.subtotal}</li>`)
        .join("");

    document.querySelector("#checkoutModal").style.display = "flex";

    // 購物車已經被後端清空，畫面也同步清空。
    document.querySelector(".productsList").innerHTML = "";
    document.querySelector(".finalPrice").innerHTML = "";
    document.querySelectorAll(".cartAmount").forEach((el) => {
        el.textContent = "0";
    });
}

document.querySelector("#modalCloseBtn").addEventListener("click", () => {
    document.querySelector("#checkoutModal").style.display = "none";
    location.href = "/shop/"; // 結帳完成後導回商店頁，可依需求調整。
});

loadCart();
