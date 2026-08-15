"""Page + cart API views for the shop app.

Step 5 only needed the pages to *render*. This step (6) adds the actual
cart logic described in the project plan:

- ``GET  /api/products/``      -> product_list
- ``POST /api/cart/add/``      -> cart_add
- ``GET  /api/cart/``          -> cart_detail
- ``POST /api/cart/remove/``   -> cart_remove
- ``POST /api/checkout/``      -> checkout

The cart is identified purely by the visitor's Django session
(``request.session.session_key``), matching the ``Cart.session_key`` /
``Cart.user`` design in ``models.py``: no login system yet, but nothing
here needs to change when one is added later.
"""
import json
import logging
import uuid
from decimal import Decimal

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from . import ecpay
from .emails import send_order_confirmation_email
from .models import Cart, CartItem, Order, OrderItem, Product

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Page views
# ---------------------------------------------------------------------------

def index(request):
    """Homepage ("漫遊日本" landing page)."""
    return render(request, "index.html")


@ensure_csrf_cookie
def shop_page(request):
    """商店頁：商品列表由 shop.js 透過 fetch("/api/products/") 動態渲染。

    ``ensure_csrf_cookie`` guarantees the ``csrftoken`` cookie exists even
    though this page has no Django <form>, since shop.js needs to read it
    from ``document.cookie`` to send the ``X-CSRFToken`` header on
    ``POST /api/cart/add/``.
    """
    return render(request, "shop.html")


@ensure_csrf_cookie
def checkout_page(request):
    """購物車／結帳頁：內容由 checkout.js 透過 fetch("/api/cart/") 動態渲染。"""
    return render(request, "checkout.html")


def about_page(request):
    """となりのトトロ（小梅の家）detail page, linked from the recommendation cards."""
    return render(request, "about.html")


def about_miyazaki(request):
    """宮崎駿について - the "about the director" overview page."""
    return render(request, "aboutM.html")


def love_page(request):
    """私のお気に入り - static favourites/listing page."""
    return render(request, "love.html")


def recommend_page(request):
    """宮殿ファンにおすすめ - static recommendations listing page."""
    return render(request, "recommend.html")


def trips_page(request):
    """となりのトトロ - static trip listing page."""
    return render(request, "trips.html")


# ---------------------------------------------------------------------------
# Cart API helpers
# ---------------------------------------------------------------------------

def get_or_create_cart(request):
    """Get (or lazily create) the Cart tied to the current browser session.

    This is the single place that decides "whose cart is this?". When a
    login system is added later, this is the only function that needs to
    change (e.g. prefer ``request.user``'s Cart over the session one, and
    merge the two on login) — every view below stays untouched.
    """
    if not request.session.session_key:
        request.session.save()
    cart, _ = Cart.objects.get_or_create(session_key=request.session.session_key)
    return cart


def build_cart_summary(cart):
    """Serialise a Cart into the JSON shape the frontend (checkout.js /
    the nav's cart-count badge) expects."""
    items = list(cart.items.select_related("product"))
    total_amount = sum((item.subtotal for item in items), Decimal("0"))
    return {
        "items": [
            {
                "item_id": item.id,
                "product_id": item.product_id,
                "name": item.product.name,
                "image": item.product.image,
                "price": float(item.product.price),
                "quantity": item.quantity,
                "subtotal": float(item.subtotal),
            }
            for item in items
        ],
        "total_amount": float(total_amount),
        "total_quantity": sum(item.quantity for item in items),
    }


# ---------------------------------------------------------------------------
# Cart API views
# ---------------------------------------------------------------------------

@require_GET
def product_list(request):
    """GET /api/products/ -> 商品列表，取代舊的 products.js 陣列。"""
    products = Product.objects.all()
    data = [
        {
            "id": product.id,
            "name": product.name,
            "price": float(product.price),
            "image": product.image,
            "stock": product.stock,
        }
        for product in products
    ]
    return JsonResponse({"products": data})


@require_POST
def cart_add(request):
    """POST /api/cart/add/ body {product_id, quantity} -> 加入或累加 CartItem。"""
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "請求格式錯誤"}, status=400)

    product = get_object_or_404(Product, id=payload.get("product_id"))
    quantity = int(payload.get("quantity", 1))
    if quantity < 1:
        return JsonResponse({"error": "數量必須大於 0"}, status=400)

    cart = get_or_create_cart(request)
    item, created = CartItem.objects.get_or_create(
        cart=cart, product=product, defaults={"quantity": quantity}
    )
    if not created:
        item.quantity += quantity
        item.save()

    return JsonResponse(build_cart_summary(cart))


@require_GET
def cart_detail(request):
    """GET /api/cart/ -> 目前購物車的完整內容（含小計與總金額）。"""
    cart = get_or_create_cart(request)
    return JsonResponse(build_cart_summary(cart))


@require_POST
def cart_remove(request):
    """POST /api/cart/remove/ body {item_id} -> 刪除該 CartItem。"""
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "請求格式錯誤"}, status=400)

    cart = get_or_create_cart(request)
    CartItem.objects.filter(cart=cart, id=payload.get("item_id")).delete()
    return JsonResponse(build_cart_summary(cart))


def _generate_merchant_trade_no(order_id: int) -> str:
    """組出送給 ECPay 的訂單編號：ECPay 規定只能英數字、長度上限 20。"""
    return f"OP{order_id}{uuid.uuid4().hex}"[:20]


@require_POST
def checkout(request):
    """POST /api/checkout/ body {email?} -> 依購物車內容建立「待付款」Order + OrderItem，並清空購物車。

    金流串接後，這裡不再直接視為「結帳完成」：訂單建立時 status 是
    ``awaiting_payment``，還要等使用者去 ECPay 收銀台完成信用卡付款、
    ``payment_ecpay_notify`` 收到付款成功通知後才會變成 ``paid``
    （確認信也是那時候才寄，見該 view 的說明）。

    回傳的 ``payment_url`` 讓前端導向 ECPay 收銀台（``payment_ecpay_create``）。
    """
    try:
        payload = json.loads(request.body) if request.body else {}
    except json.JSONDecodeError:
        payload = {}
    email = (payload.get("email") or "").strip()

    cart = get_or_create_cart(request)
    items = list(cart.items.select_related("product"))
    if not items:
        return JsonResponse({"error": "購物車是空的"}, status=400)

    total_amount = sum((item.subtotal for item in items), Decimal("0"))
    order = Order.objects.create(
        session_key=request.session.session_key,
        total_amount=total_amount,
        email=email or None,
        status="awaiting_payment",
    )
    order.merchant_trade_no = _generate_merchant_trade_no(order.id)
    order.save(update_fields=["merchant_trade_no"])

    order_items_data = []
    for item in items:
        OrderItem.objects.create(
            order=order,
            product=item.product,
            product_name=item.product.name,
            price=item.product.price,
            quantity=item.quantity,
        )
        order_items_data.append(
            {
                "name": item.product.name,
                "price": float(item.product.price),
                "quantity": item.quantity,
                "subtotal": float(item.subtotal),
            }
        )

    # 訂單（連同商品明細快照）已經建好了，購物車的任務結束，清空它。
    cart.items.all().delete()

    return JsonResponse(
        {
            "order_id": order.id,
            "total_amount": float(total_amount),
            "total_quantity": sum(item.quantity for item in items),
            "items": order_items_data,
            "payment_url": reverse("payment_ecpay_create", kwargs={"order_id": order.id}),
        }
    )


# ---------------------------------------------------------------------------
# ECPay 金流串接
# ---------------------------------------------------------------------------

@require_GET
def payment_ecpay_create(request, order_id):
    """GET /payment/ecpay/<order_id>/create/ -> 組好 ECPay 參數，渲染自動送出的表單。

    使用者從購物車頁按下「結帳」後，瀏覽器會被導到這個頁面；頁面本身不是
    給人看的，只是一個隱藏表單 + 載入後自動 submit()，把瀏覽器帶去 ECPay
    收銀台（``ECPAY_API_URL``）完成信用卡付款。
    """
    order = get_object_or_404(Order, id=order_id, status="awaiting_payment")

    return_url = ecpay.build_absolute_url(request, "payment_ecpay_notify")
    client_back_url = ecpay.build_absolute_url(
        request, "payment_ecpay_return", order_id=order.id
    )
    params = ecpay.build_aio_checkout_params(order, return_url, client_back_url)

    return render(
        request,
        "payment/ecpay_redirect.html",
        {"ecpay_api_url": settings.ECPAY_API_URL, "params": params},
    )


@csrf_exempt
@require_POST
def payment_ecpay_notify(request):
    """POST /payment/ecpay/notify/ -> ECPay 的 Server 端付款結果通知（webhook）。

    這是 ECPay 的伺服器直接呼叫的端點，不是我們自己的前端，所以：
    - 要 ``@csrf_exempt``（ECPay 不會帶我們的 CSRF token）。
    - 一定要驗證 ``CheckMacValue``，不然任何人都可以偽造「付款成功」的請求。
    - 不管成功或失敗，都要照 ECPay 規定的格式回應純文字，讓 ECPay 知道
      我們已經收到通知，避免它一直重送。
    """
    payload = request.POST.dict()

    if not ecpay.verify_notify_check_mac_value(payload):
        logger.warning("ECPay notify CheckMacValue 驗證失敗: %s", payload)
        return HttpResponse("0|CheckMacValue Error")

    merchant_trade_no = payload.get("MerchantTradeNo")
    try:
        order = Order.objects.get(merchant_trade_no=merchant_trade_no)
    except Order.DoesNotExist:
        logger.warning("ECPay notify 找不到對應訂單: %s", merchant_trade_no)
        return HttpResponse("0|Order Not Found")

    if payload.get("RtnCode") == "1":
        if order.status != "paid":
            order.status = "paid"
            order.ecpay_trade_no = payload.get("TradeNo", "")
            order.paid_at = timezone.now()
            order.save(update_fields=["status", "ecpay_trade_no", "paid_at"])

            # 這裡才是真正確認「有收到錢」的時間點，寄確認信也挪到這裡
            # （見開發計畫「串接綠界金流ECPay」的說明），避免使用者中途
            # 放棄付款卻收到一封「訂單確認信」。
            try:
                send_order_confirmation_email(order)
            except Exception:
                logger.exception(
                    "Failed to send confirmation email for order #%s", order.id
                )
    else:
        order.status = "failed"
        order.save(update_fields=["status"])

    # ECPay 規定：驗證成功一律只回這 4 個字元的純文字，不能是 HTML。
    return HttpResponse("1|OK")


@require_GET
def payment_ecpay_return(request, order_id):
    """GET /payment/ecpay/<order_id>/return/ -> ECPay 的 ClientBackURL，付款後瀏覽器導回頁。

    注意：這只是使用者體驗用的頁面，實際付款是否成功要看資料庫裡
    ``Order.status``（由 ``payment_ecpay_notify`` 這個 Server 通知更新），
    不能只憑「瀏覽器有被導回來」就當作付款成功。
    """
    order = get_object_or_404(Order, id=order_id)
    return render(request, "payment/ecpay_return.html", {"order": order})


@require_GET
def order_status(request, order_id):
    """GET /api/orders/<order_id>/status/ -> 給付款返回頁輪詢目前的訂單狀態。"""
    order = get_object_or_404(Order, id=order_id)
    return JsonResponse(
        {
            "order_id": order.id,
            "status": order.status,
            "status_display": order.get_status_display(),
            "total_amount": float(order.total_amount),
        }
    )
