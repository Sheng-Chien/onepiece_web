"""商店領域的 Model：商品目錄、訪客/會員購物車、以及訂單。

設計說明：
- Cart.user / Order.user 都設為 nullable，讓目前還沒有登入系統的訪客
  (只靠 Django 的 session_key 識別) 也能使用購物車。之後加上登入功能時，
  只需把 session 購物車的 CartItem 搬移/合併到登入使用者的 Cart 即可，
  不需要更動這裡的資料表結構。
"""

from django.conf import settings
from django.db import models


class Product(models.Model):
    """商店中販售的單一商品。

    取代原本寫死在 ``products.js`` 的陣列，改用 Django Admin 管理資料，
    不用再手動修改 JS 檔案。
    """

    name = models.CharField(max_length=100)
    # decimal_places=0 是因為原網站的價格都是整數台幣，沒有小數點。
    price = models.DecimalField(max_digits=10, decimal_places=0)
    image = models.CharField(
        max_length=255,
        help_text="靜態圖片路徑，例如 img/xxx.png",
    )
    stock = models.PositiveIntegerField(default=999)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.name


class Cart(models.Model):
    """購物車，訪客用 session 識別。

    ``user`` 欄位先設為 nullable，日後要加登入功能時：
    登入當下把該 session 對應的 CartItem 搬到（或合併數量）該 user 的
    Cart 上即可，這張表的結構完全不用改，也不需要重新 migration。
    """

    session_key = models.CharField(
        max_length=40, unique=True, null=True, blank=True
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Cart#{self.pk} (session={self.session_key})"


class CartItem(models.Model):
    """購物車中的一筆商品項目（含選購數量）。"""

    cart = models.ForeignKey(Cart, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        # 同一個購物車裡，同一項商品只能有一筆紀錄；
        # 重複加入同商品時應該是數量累加，而不是產生重複的資料列。
        unique_together = ("cart", "product")

    def __str__(self) -> str:
        return f"{self.product.name} x {self.quantity}"

    @property
    def subtotal(self):
        """小計 = 單價 * 數量。"""
        return self.product.price * self.quantity


class Order(models.Model):
    """一筆已完成的結帳訂單，記錄結帳當下購物車的快照。"""

    STATUS_CHOICES = [
        ("pending", "待處理"),
        # 訂單已建立、正要導去 ECPay 收銀台，尚未收到付款結果。
        ("awaiting_payment", "待付款"),
        ("paid", "已付款"),
        ("failed", "付款失敗"),
        ("cancelled", "已取消"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    # 保留給訪客結帳使用（還沒有 user）；即使沒有登入系統，
    # 也能靠 session_key 追蹤是哪個瀏覽器 session 下的訂單。
    session_key = models.CharField(max_length=40, null=True, blank=True)
    # 訪客結帳時前端可選填的聯絡信箱，用來寄送步驟 14 的消費明細通知信；
    # 日後接會員系統可改成預設帶入 user.email，欄位維持 nullable 不用動結構。
    email = models.EmailField(blank=True, null=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=0)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="pending"
    )
    # ECPay 金流串接（開發計畫「串接綠界金流ECPay」）新增的欄位。
    # merchant_trade_no 是我們送給 ECPay 的訂單編號（ECPay 規定限英數字、長度20），
    # 拿來在收到 Server 通知時反查是哪一筆 Order。
    merchant_trade_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
    # ecpay_trade_no 是 ECPay 那邊自己產生的交易編號，方便日後對帳/客服查詢。
    ecpay_trade_no = models.CharField(max_length=30, null=True, blank=True)
    # 收到 ECPay 付款成功 Server 通知的時間點；status 變成 paid 的當下一起寫入。
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Order#{self.pk} ({self.get_status_display()})"


class OrderItem(models.Model):
    """訂單中的一筆商品項目。

    這裡會把下單當下的商品名稱/價格快照存起來（``product_name`` /
    ``price``），這樣即使之後 Product 改名、改價、甚至被刪除，
    這筆訂單歷史紀錄仍然保持正確不變。
    """

    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=0)
    quantity = models.PositiveIntegerField()

    def __str__(self) -> str:
        return f"{self.product_name} x {self.quantity}"

    @property
    def subtotal(self):
        return self.price * self.quantity
