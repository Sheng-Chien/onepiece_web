"""購物車 API 的自動化測試（開發計畫步驟 12）。

把步驟 11 手動跑過一次的流程（加入 -> 查看 -> 刪除重算 -> 結帳 -> 清空）
變成可重複執行的 `TestCase`，涵蓋 `cart_add` / `cart_remove` / `checkout`
三個 view 的主要情境與邊界案例。
"""
import json
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from . import ecpay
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
    #
    # 串接 ECPay 之後，POST /api/checkout/ 只是把購物車轉成一筆
    # status="awaiting_payment" 的訂單並給前端 payment_url，
    # 還不算「結帳完成」，所以這裡不再驗證 email 通知信（那個移到
    # payment_ecpay_notify，見下面「步驟：ECPay 金流通知」的測試）。

    def test_checkout_creates_awaiting_payment_order_and_clears_cart(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 2})
        self._post_json("api_cart_add", {"product_id": self.product_b.id, "quantity": 1})

        response = self._post_json("api_checkout")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["total_amount"], 400.0)
        self.assertEqual(data["total_quantity"], 3)
        self.assertEqual(len(data["items"]), 2)
        self.assertIn("payment_url", data)

        order = Order.objects.get(id=data["order_id"])
        self.assertEqual(order.total_amount, Decimal("400"))
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.status, "awaiting_payment")
        self.assertTrue(order.merchant_trade_no)

        # 結帳成功後，該 session 的購物車應該被清空（但 Cart 本身不會被刪除）。
        cart = Cart.objects.get()
        self.assertEqual(cart.items.count(), 0)

        # 還沒收到 ECPay 的付款通知，不應該提早寄確認信。
        self.assertEqual(len(mail.outbox), 0)

    def test_checkout_with_empty_cart_returns_error_without_creating_order(self):
        response = self._post_json("api_checkout")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_checkout_saves_optional_email_without_sending_yet(self):
        self._post_json("api_cart_add", {"product_id": self.product_a.id, "quantity": 1})

        response = self._post_json("api_checkout", {"email": "customer@example.com"})
        self.assertEqual(response.status_code, 200)

        order = Order.objects.get(id=response.json()["order_id"])
        self.assertEqual(order.email, "customer@example.com")
        self.assertEqual(len(mail.outbox), 0)


class EcpayCheckMacValueTests(TestCase):
    """驗證 `ecpay.generate_check_mac_value` 的簽章邏輯本身是自洽的。"""

    @override_settings(ECPAY_HASH_KEY="testhashkey123", ECPAY_HASH_IV="testhashiv1234")
    def test_generate_check_mac_value_is_deterministic(self):
        params = {"MerchantID": "2000132", "TotalAmount": 100, "MerchantTradeNo": "OP1abc"}
        mac1 = ecpay.generate_check_mac_value(params)
        mac2 = ecpay.generate_check_mac_value(params)
        self.assertEqual(mac1, mac2)
        # ECPay 規定一定是大寫的 SHA256 hex digest（64 個字元）。
        self.assertEqual(len(mac1), 64)
        self.assertEqual(mac1, mac1.upper())

    @override_settings(ECPAY_HASH_KEY="testhashkey123", ECPAY_HASH_IV="testhashiv1234")
    def test_generate_check_mac_value_ignores_key_order(self):
        params_a = {"A": "1", "B": "2", "C": "3"}
        params_b = {"C": "3", "A": "1", "B": "2"}
        self.assertEqual(
            ecpay.generate_check_mac_value(params_a),
            ecpay.generate_check_mac_value(params_b),
        )

    @override_settings(ECPAY_HASH_KEY="testhashkey123", ECPAY_HASH_IV="testhashiv1234")
    def test_generate_check_mac_value_ignores_existing_check_mac_value_field(self):
        params = {"A": "1", "B": "2"}
        expected = ecpay.generate_check_mac_value(params)
        with_stale_mac = {**params, "CheckMacValue": "SOMETHING-STALE"}
        self.assertEqual(ecpay.generate_check_mac_value(with_stale_mac), expected)

    @override_settings(ECPAY_HASH_KEY="testhashkey123", ECPAY_HASH_IV="testhashiv1234")
    def test_verify_notify_check_mac_value_round_trip(self):
        payload = {"MerchantTradeNo": "OP1abc", "RtnCode": "1", "TradeNo": "12345"}
        payload["CheckMacValue"] = ecpay.generate_check_mac_value(payload)
        self.assertTrue(ecpay.verify_notify_check_mac_value(payload))

        payload["RtnCode"] = "0"  # 竄改內容但沒有重算簽章
        self.assertFalse(ecpay.verify_notify_check_mac_value(payload))


class EcpayNotifyViewTests(TestCase):
    """`payment_ecpay_notify` webhook：驗簽、更新訂單狀態、寄確認信。"""

    def setUp(self):
        self.product = Product.objects.create(
            name="測試商品", price=Decimal("100"), image="img/a.png", stock=10
        )
        self.client.post(
            reverse("api_cart_add"),
            data=json.dumps({"product_id": self.product.id, "quantity": 1}),
            content_type="application/json",
        )
        response = self.client.post(
            reverse("api_checkout"),
            data=json.dumps({"email": "customer@example.com"}),
            content_type="application/json",
        )
        self.order = Order.objects.get(id=response.json()["order_id"])

    def _notify_payload(self, rtn_code="1"):
        payload = {
            "MerchantID": "2000132",
            "MerchantTradeNo": self.order.merchant_trade_no,
            "TradeNo": "2110250000000000",
            "RtnCode": rtn_code,
            "RtnMsg": "Succeeded" if rtn_code == "1" else "Failed",
        }
        payload["CheckMacValue"] = ecpay.generate_check_mac_value(payload)
        return payload

    def test_notify_with_valid_mac_marks_order_paid_and_sends_email(self):
        response = self.client.post(reverse("payment_ecpay_notify"), data=self._notify_payload())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), "1|OK")

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "paid")
        self.assertEqual(self.order.ecpay_trade_no, "2110250000000000")
        self.assertIsNotNone(self.order.paid_at)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["customer@example.com"])

    def test_notify_is_idempotent_and_does_not_resend_email_on_retry(self):
        payload = self._notify_payload()
        self.client.post(reverse("payment_ecpay_notify"), data=payload)
        self.client.post(reverse("payment_ecpay_notify"), data=payload)  # ECPay 有時會重送

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "paid")
        self.assertEqual(len(mail.outbox), 1)

    def test_notify_with_failed_payment_marks_order_failed_without_email(self):
        response = self.client.post(
            reverse("payment_ecpay_notify"), data=self._notify_payload(rtn_code="0")
        )
        self.assertEqual(response.content.decode(), "1|OK")

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "failed")
        self.assertEqual(len(mail.outbox), 0)

    def test_notify_with_tampered_check_mac_value_is_rejected(self):
        payload = self._notify_payload()
        payload["RtnCode"] = "1"
        payload["TotalAmount"] = "999999"  # 竄改，但沒有重算 CheckMacValue

        response = self.client.post(reverse("payment_ecpay_notify"), data=payload)

        self.assertEqual(response.content.decode(), "0|CheckMacValue Error")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "awaiting_payment")
        self.assertEqual(len(mail.outbox), 0)
