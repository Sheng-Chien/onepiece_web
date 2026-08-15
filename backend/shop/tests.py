"""購物車 API 的自動化測試（開發計畫步驟 12）。

把步驟 11 手動跑過一次的流程（加入 -> 查看 -> 刪除重算 -> 結帳 -> 清空）
變成可重複執行的 `TestCase`，涵蓋 `cart_add` / `cart_remove` / `checkout`
三個 view 的主要情境與邊界案例。
"""
import json
from decimal import Decimal

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import Cart, CartItem, Order, Product


class CartApiTests(TestCase):
    """`/api/products/`、`/api/cart/...`、`/api/checkout/` 的行為驗證。"""

    def setUp(self):
        self.product_a = Product.objects.create(
            name="測試商品A", price=Decimal("100"), image="img/a.png", stock=10
        )
        self.product_b = Product.objects.create(
            name="測試商品B", price=Decimal("200"), image="img/b.png", stock=10
        )

    def _post_json(self, url_name, payload=None):
        """POST 一個 JSON body 到指定的 API，模擬 shop.js/checkout.js 的 fetch 呼叫。"""
        return self.client.post(
            reverse(url_name),
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    # -- product_list ---------------------------------------------------

    def test_product_list_returns_all_products(self):
        # 注意：shop.0003_seed_products 這個資料遷移在測試資料庫也會套用，
        # 所以除了 setUp() 建立的 2 筆測試商品外，還會有 12 筆種子商品，
        # 這裡只驗證 setUp() 建立的商品確實有出現在回應中，不假設總數。
        response = self.client.get(reverse("api_product_list"))
        self.assertEqual(response.status_code, 200)
        data = response.json()

        names = {product["name"] for product in data["products"]}
        self.assertIn(self.product_a.name, names)
        self.assertIn(self.product_b.name, names)

    # -- cart_add ---------------------------------------------------------

    def test_cart_add_creates_cart_item(self):
        response = self._post_json(
            "api_cart_add", {"product_id": self.product_a.id, "quantity": 2}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_quantity"], 2)
        self.assertEqual(data["total_amount"], 200.0)

        cart = Cart.objects.get()
        self.assertEqual(cart.items.count(), 1)
        self.assertEqual(cart.items.first().quantity, 2)

    def test_cart_add_same_product_increments_quantity_instead_of_duplicating(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 1})
        response = self._post_json(
            "api_cart_add", {"product_id": self.product_a.id, "quantity": 3}
        )
        data = response.json()

        # 同一商品重複加入應該是數量累加（1 + 3 = 4），而不是產生第二筆 CartItem。
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["quantity"], 4)
        self.assertEqual(CartItem.objects.count(), 1)

    def test_cart_add_missing_product_returns_404(self):
        response = self._post_json("api_cart_add", {"product_id": 9999, "quantity": 1})
        self.assertEqual(response.status_code, 404)

    # -- cart_detail --------------------------------------------------------

    def test_cart_detail_returns_current_cart_contents(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 1})
        self._post_json("api_cart_add", {"product_id": self.product_b.id, "quantity": 2})

        response = self.client.get(reverse("api_cart_detail"))
        data = response.json()

        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["total_amount"], 500.0)  # 100*1 + 200*2
        self.assertEqual(data["total_quantity"], 3)

    # -- cart_remove ----------------------------------------------------

    def test_cart_remove_deletes_item_and_recalculates_total(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 1})
        add_response = self._post_json(
            "api_cart_add", {"product_id": self.product_b.id, "quantity": 1}
        )
        item_id = add_response.json()["items"][1]["item_id"]

        response = self._post_json("api_cart_remove", {"item_id": item_id})
        data = response.json()

        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["total_amount"], 100.0)
        self.assertFalse(CartItem.objects.filter(id=item_id).exists())

    # -- checkout ---------------------------------------------------------

    def test_checkout_creates_order_and_clears_cart(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 2})
        self._post_json("api_cart_add", {"product_id": self.product_b.id, "quantity": 1})

        response = self._post_json("api_checkout")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["total_amount"], 400.0)
        self.assertEqual(data["total_quantity"], 3)
        self.assertEqual(len(data["items"]), 2)

        order = Order.objects.get(id=data["order_id"])
        self.assertEqual(order.total_amount, Decimal("400"))
        self.assertEqual(order.items.count(), 2)

        # 結帳成功後，該 session 的購物車應該被清空（但 Cart 本身不會被刪除）。
        cart = Cart.objects.get()
        self.assertEqual(cart.items.count(), 0)

    def test_checkout_with_empty_cart_returns_error_without_creating_order(self):
        response = self._post_json("api_checkout")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())

    # -- 步驟 14：結帳完成通知信 -------------------------------------------

    def test_checkout_with_email_sends_confirmation_email(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 1})

        response = self._post_json("api_checkout", {"email": "customer@example.com"})
        self.assertEqual(response.status_code, 200)

        order = Order.objects.get(id=response.json()["order_id"])
        self.assertEqual(order.email, "customer@example.com")

        # Django 測試環境會自動把 EMAIL_BACKEND 換成 locmem，
        # 寄出的信會被存進 mail.outbox 而不會真的發信出去。
        self.assertEqual(len(mail.outbox), 1)
        sent_email = mail.outbox[0]
        self.assertIn(f"#{order.id}", sent_email.subject)
        self.assertEqual(sent_email.to, ["customer@example.com"])
        self.assertIn(self.product_a.name, sent_email.body)

    def test_checkout_without_email_does_not_send_email(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 1})

        response = self._post_json("api_checkout")
        self.assertEqual(response.status_code, 200)

        order = Order.objects.get(id=response.json()["order_id"])
        self.assertIsNone(order.email)
        self.assertEqual(len(mail.outbox), 0)
