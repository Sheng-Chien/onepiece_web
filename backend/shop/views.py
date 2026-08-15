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
from decimal import Decimal

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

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


@require_POST
def checkout(request):
    """POST /api/checkout/ body {email?} -> 依購物車內容建立 Order + OrderItem，並清空購物車。

    Returns the full order summary (items/total_amount/order_id) in one
    response so the frontend can show a "結帳完成" confirmation without a
    second round-trip (used by step 10's popup).

    ``email`` 是選填欄位（步驟 14）：訪客結帳頁上可以填一個聯絡信箱，
    填了的話訂單建立成功後會寄送消費明細通知信。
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
    )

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

    # Checkout succeeded -> the session's cart is now empty again.
    cart.items.all().delete()

    # 寄信失敗（例如 Gmail 帳密設定錯誤）不應該讓已經成立的訂單看起來像失敗，
    # 所以用 try/except 包住，只記 log，不讓例外往外傳到這個 view。
    try:
        send_order_confirmation_email(order)
    except Exception:
        logger.exception("Failed to send confirmation email for order #%s", order.id)

    return JsonResponse(
        {
            "order_id": order.id,
            "total_amount": float(total_amount),
            "total_quantity": sum(item.quantity for item in items),
            "items": order_items_data,
        }
    )
