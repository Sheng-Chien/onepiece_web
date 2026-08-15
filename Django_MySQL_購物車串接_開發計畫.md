# Django + MySQL 購物車串接計畫

## 決策摘要（依你的回覆）
- 前端頁面改為 Django Template，由 Django 一起 serve，避免 CORS 問題。
- 購物車先用 **Session（訪客購物車）**，但 Model 設計預留 `user` 欄位，未來加會員登入時可直接把 Session 購物車「過戶」給登入的使用者，不用重做資料表。
- 商品資料從 `products.js` 遷移到 Django Model + MySQL，用 Django Admin 管理。
- API 採用「初學者友善」方案：**純 Django Function-Based View + JsonResponse**，不引入 DRF，減少要學的抽象概念（Serializer/ViewSet 之後有需要再升級）。

## 整體架構圖

```mermaid
flowchart LR
    Browser["瀏覽器 (shop.html / checkout.html)"]
    subgraph Django["Django 專案 mysite"]
        Views["shop/views.py\n(product_list, cart_add, cart_detail, cart_remove, checkout)"]
        Models["shop/models.py\n(Product, Cart, CartItem, Order, OrderItem)"]
        Templates["templates/*.html"]
    end
    DB[("MySQL")]

    Browser -- "GET 頁面" --> Templates
    Browser -- "fetch() JSON API" --> Views
    Views --> Models
    Models --> DB
    Templates -. "由 Django render" .-> Browser
```

## 專案結構

```
mysite/                  # django-admin startproject
  mysite/settings.py     # MySQL 連線設定, STATICFILES_DIRS, TEMPLATES DIR
  mysite/urls.py
  shop/                  # python manage.py startapp shop
    models.py
    views.py
    urls.py
    admin.py
    templates/
      index.html
      shop.html
      checkout.html
      base.html          # 共用 nav / footer（用 {% include %} 抽出 nav.html）
  static/
    index.css / shop.css / checkout.js ... (搬移現有 css/js)
    img/                 # 搬移現有圖片
```

## 資料庫設計（`shop/models.py`）

```python
from django.conf import settings
from django.db import models


class Product(models.Model):
    """Product available in the online shop."""
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=0)
    image = models.CharField(max_length=255, help_text="static image path, e.g. img/xxx.png")
    stock = models.PositiveIntegerField(default=999)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name


class Cart(models.Model):
    """Shopping cart, identified by session for guests.

    `user` is nullable now so we can attach a login system later:
    on login, move all CartItem rows from the session cart to the
    user's cart (merge), then keep using this same table.
    """
    session_key = models.CharField(max_length=40, unique=True, null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ("cart", "product")

    @property
    def subtotal(self):
        return self.product.price * self.quantity


class Order(models.Model):
    STATUS_CHOICES = [("pending", "待處理"), ("paid", "已付款"), ("cancelled", "已取消")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    session_key = models.CharField(max_length=40, null=True, blank=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=100)  # snapshot at purchase time
    price = models.DecimalField(max_digits=10, decimal_places=0)
    quantity = models.PositiveIntegerField()
```

## API 端點設計（`shop/views.py` + `shop/urls.py`）

所有 API 統一回傳 JSON，前端用 `fetch(url, {credentials: "same-origin"})`。

- `GET /api/products/` -> 商品列表，取代 `products.js`
- `POST /api/cart/add/` body `{product_id, quantity}` -> 取得/建立目前 session 的 Cart，加入或累加 CartItem
- `GET /api/cart/` -> 回傳購物車項目（含 product 名稱/圖片/單價/數量/小計）與 `total_amount`, `total_count`
- `POST /api/cart/remove/` body `{item_id}` -> 刪除該 CartItem
- `POST /api/cart/update/` body `{item_id, quantity}` -> 修改數量（可選，先做基本版可省略，先只做刪除+加入）
- `POST /api/checkout/` -> 依目前購物車建立 Order + OrderItem，清空購物車，回傳訂單編號

核心輔助函式（取得/建立當前訪客購物車，之後要接會員只要改這裡）：

```python
def get_or_create_cart(request):
    if not request.session.session_key:
        request.session.save()
    cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
    return cart
```

`cart_add` 範例：

```python
@require_POST
def cart_add(request):
    data = json.loads(request.body)
    product = get_object_or_404(Product, id=data["product_id"])
    cart = get_or_create_cart(request)
    item, created = CartItem.objects.get_or_create(cart=cart, product=product)
    if not created:
        item.quantity += int(data.get("quantity", 1))
    else:
        item.quantity = int(data.get("quantity", 1))
    item.save()
    return JsonResponse({"cart_count": cart.items.count(), "total_quantity": sum(i.quantity for i in cart.items.all())})
```

CSRF：因為 Session-based cart 需要保護 POST，會在 `base.html` 用 `{% csrf_token %}` 搭配 JS 從 cookie 讀 `csrftoken` 放進 `X-CSRFToken` header（不用 `@csrf_exempt`，讓學習過程包含正確的 CSRF 處理）。

`checkout` view 需回傳完整訂單摘要，讓前端可以直接渲染彈跳視窗，不用再多打一次 API：

```python
@require_POST
def checkout(request):
    cart = get_or_create_cart(request)
    items = list(cart.items.select_related("product"))
    if not items:
        return JsonResponse({"error": "購物車是空的"}, status=400)

    total_amount = sum(i.subtotal for i in items)
    order = Order.objects.create(
        session_key=request.session.session_key,
        total_amount=total_amount,
    )
    order_items_data = []
    for i in items:
        OrderItem.objects.create(
            order=order,
            product=i.product,
            product_name=i.product.name,
            price=i.product.price,
            quantity=i.quantity,
        )
        order_items_data.append({
            "name": i.product.name,
            "price": float(i.product.price),
            "quantity": i.quantity,
            "subtotal": float(i.subtotal),
        })

    cart.items.all().delete()  # 清空購物車

    return JsonResponse({
        "order_id": order.id,
        "total_amount": float(total_amount),
        "total_quantity": sum(i.quantity for i in items),
        "items": order_items_data,
    })
```

## 前端整合重點

- `shop.html`：移除 `import {cards} from "products.js"`，改成 `fetch("/api/products/")` 動態渲染商品卡片；「加入購物車」按鈕改成 POST `/api/cart/add/`。
- `checkout.html`（購物車頁）：頁面載入時 `fetch("/api/cart/")`，動態渲染：
  - 每項商品圖片、名稱、單價、數量
  - 每項「刪除」按鈕 -> POST `/api/cart/remove/` 後重新渲染
  - 總金額（`total_amount`）
  - 「確認結帳」按鈕 -> 彈出確認（`confirm()`）-> POST `/api/checkout/` -> 成功後開啟「結帳完成」彈跳視窗（見下方）
- `index.html`（及其他頁面）nav 的購物車圖示：
  - `href=""` 改成 `{% url 'checkout_page' %}`
  - 頁面載入時 fetch 購物車數量，更新 `.cartAmount`（可用共用的小段 JS 放在 `base.html`）

## 結帳完成彈跳視窗（本次要做的功能）

不引入額外的 Modal 套件，用最單純的 HTML + CSS + JS 做一個蓋在畫面上的浮層，放在 `checkout.html`：

```html
<div id="checkoutModal" class="modal-overlay" style="display:none;">
  <div class="modal-box">
    <h2>結帳完成</h2>
    <p>訂單編號：<span id="modalOrderId"></span></p>
    <ul id="modalItemList"></ul>
    <p class="modal-total">總金額：$<span id="modalTotal"></span></p>
    <button id="modalCloseBtn">關閉</button>
  </div>
</div>
```

`checkout.js` 送出結帳後用回傳的 `items` / `total_amount` / `order_id` 填內容並顯示：

```javascript
async function handleCheckout() {
    if (!confirm("確定要結帳嗎？")) return;

    const res = await fetch("/api/checkout/", {
        method: "POST",
        headers: { "X-CSRFToken": getCsrfToken() },
        credentials: "same-origin",
    });
    const data = await res.json();

    if (!res.ok) {
        alert(data.error || "結帳失敗，請稍後再試");
        return;
    }

    document.querySelector("#modalOrderId").textContent = data.order_id;
    document.querySelector("#modalTotal").textContent = data.total_amount;
    document.querySelector("#modalItemList").innerHTML = data.items
        .map((item) => `<li>${item.name} x ${item.quantity} = $${item.subtotal}</li>`)
        .join("");

    document.querySelector("#checkoutModal").style.display = "flex";
    document.querySelector(".productsList").innerHTML = "";  // 清空畫面上的購物車列表
    document.querySelector(".cartAmount").textContent = "0";
}

document.querySelector("#modalCloseBtn").addEventListener("click", () => {
    document.querySelector("#checkoutModal").style.display = "none";
    location.href = "/shop/";  // 結帳完成後導回商店頁，可依需求調整
});
```

CSS（加進 `checkout.js` 對應的樣式檔，例如 `static/checkout.css` 或現有的樣式檔）用 `position: fixed; inset: 0; background: rgba(0,0,0,.5);` 做半透明遮罩，`.modal-box` 置中顯示，細節在實作階段補上。

## 開發步驟（Todos）

1. 環境準備：安裝 Django、mysqlclient（或 PyMySQL），建立 MySQL 資料庫與使用者
2. `django-admin startproject mysite`，建立 `shop` app，設定 `settings.py`（DATABASES, TEMPLATES, STATICFILES）
3. 撰寫 `models.py`（Product, Cart, CartItem, Order, OrderItem），跑 `makemigrations` / `migrate`
4. 建立 `admin.py` 註冊 Product/Order，用 Django Admin 建立測試商品資料（取代 products.js 的 12 個商品）
5. 搬移現有 html/css/js/img 到 Django 的 `templates/` `static/` 結構，抽出共用 `nav.html`/`base.html`
6. 撰寫 `shop/urls.py` + `shop/views.py`：頁面 view（首頁/商店/購物車）與 API view（products, cart add/detail/remove, checkout）
7. 改寫 `shop.js`：改用 fetch 打 `/api/products/`、`/api/cart/add/`
8. 改寫 `checkout.js`：改用 fetch 打 `/api/cart/`、`/api/cart/remove/`、`/api/checkout/`，動態顯示商品項目/數量/金額/刪除按鈕/總金額/結帳按鈕
9. 處理 CSRF token 傳遞（fetch header）
10. `checkout` view 回傳完整訂單摘要（items/total_amount/order_id），並在 `checkout.html` 加上「結帳完成」彈跳視窗，顯示商品項目、數量、總金額
11. 手動測試流程：加入商品 -> 查看購物車數量 -> 進入購物車頁確認項目與金額 -> 刪除商品確認金額重算 -> 結帳 -> 確認彈跳視窗內容與 Django Admin 的 Order/OrderItem 資料一致
12. 撰寫基本 Django `TestCase`（tests.py）：測試加入購物車、刪除、結帳後 Cart 清空、Order 建立成功、以及 checkout 回傳內容包含正確的 items/total_amount
13. （備註，先不做）預留未來會員登入時的購物車過戶邏輯說明
14. （下一階段，先不做）Gmail 寄送消費明細通知，設計與驗證步驟已記錄於下方「未來擴充」章節

## 測試計畫
- 單元測試：`shop/tests.py` 針對 `cart_add`, `cart_remove`, `checkout` 三個 view 各寫 1-2 個 `TestCase`，驗證 HTTP 狀態碼與資料庫狀態（CartItem 數量、Order 是否建立、總金額計算是否正確）。
- 手動端對端測試：依「開發步驟 11」的流程在瀏覽器實際操作一次，確認畫面顯示與資料庫紀錄一致。

## 未來會員登入擴充備註
- `Cart.user` 與 `Order.user` 欄位已預留為 nullable，日後加入登入功能時，只需在 `login` 的 signal 或 view 中，把目前 `session_key` 對應的 Cart 之 CartItem 搬移（或合併數量）到該 `user` 對應的 Cart，即可無痛升級，不需更動現有資料表結構。

## 未來擴充（下一階段，本次先不實作）：Gmail 寄送消費明細通知

先記錄設計，等本次購物車 + 結帳彈跳視窗完成、驗證沒問題後再排下一階段開工。

### 前置準備
- 需要消費者 email：`Order` model 加一個 `email = models.EmailField(blank=True, null=True)`，結帳時前端多帶一個 email 欄位（或未來會員系統直接用 `user.email`）。
- Gmail 需開「應用程式密碼」（App Password，需先開啟兩步驟驗證），不要把帳密寫死在程式碼裡，改用環境變數。

### Django 設定（`settings.py`，之後開工時新增）

```python
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ["GMAIL_USER"]
EMAIL_HOST_PASSWORD = os.environ["GMAIL_APP_PASSWORD"]
DEFAULT_FROM_EMAIL = EMAIL_HOST_USER
```

### 寄信邏輯（`shop/emails.py`，之後開工時新增）

```python
from django.core.mail import send_mail
from django.template.loader import render_to_string


def send_order_confirmation_email(order):
    """Send a plain-text order confirmation email to the customer.

    Called right after an Order is successfully created in the
    checkout view. Kept as a separate function so it can later be
    wrapped in a Celery task for async sending without touching
    the checkout view logic.
    """
    if not order.email:
        return
    subject = f"【漫遊日本】訂單確認 #{order.id}"
    message = render_to_string("emails/order_confirmation.txt", {"order": order})
    send_mail(subject, message, None, [order.email])
```

- 在 `checkout` view 建立 `order` 成功之後呼叫 `send_order_confirmation_email(order)`。
- 初期先用同步寄送（簡單好懂）；若之後量大導致結帳變慢，再改成 Celery 非同步任務（`send_order_confirmation_email.delay(order.id)`），架構不用大改。

### 驗證步驟（開工時使用）
1. 用自己的 Gmail 帳號申請 App Password，設定環境變數 `GMAIL_USER` / `GMAIL_APP_PASSWORD`。
2. 本機先用 `python manage.py shell` 手動呼叫 `send_order_confirmation_email(order)` 測試能否收到信。
3. 走一次完整結帳流程，確認：
   - 資料庫 `Order.email` 有正確存值
   - 實際信箱收到內容包含商品項目、數量、總金額的信件
   - 故意讓 `EMAIL_HOST_PASSWORD` 錯誤，確認寄信失敗不會讓整個結帳 API 500 壞掉（用 `try/except` 包住寄信，失敗只記 log，不影響訂單已建立的事實）。
