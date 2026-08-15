"""Django Admin 設定：管理商品目錄、購物車與訂單。"""

from django.contrib import admin
from django.templatetags.static import static
from django.utils.html import format_html

from .models import Cart, CartItem, Order, OrderItem, Product


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """商品管理：取代原本寫死在 products.js 的商品陣列。

    ``image`` 欄位只是存靜態路徑的 CharField（例如 ``img/xxx.png``），
    不是真正的圖片上傳欄位，所以 Admin 預設只會顯示這串文字。
    ``image_preview`` 額外把它組成 ``<img>`` 標籤，讓列表能直接看到縮圖。
    """

    list_display = ("id", "name", "price", "stock", "image_preview", "image")
    search_fields = ("name",)
    list_editable = ("price", "stock")

    @admin.display(description="圖片預覽")
    def image_preview(self, obj):
        if not obj.image:
            return "（無圖片）"
        return format_html(
            '<img src="{}" style="height:50px;width:50px;object-fit:contain;" />',
            static(obj.image),
        )


class OrderItemInline(admin.TabularInline):
    """訂單明細為結帳當下的快照，成立後不應再被手動修改。"""

    model = OrderItem
    extra = 0
    fields = ("product_name", "price", "quantity")
    readonly_fields = ("product_name", "price", "quantity")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """訂單管理：方便手動測試結帳流程時核對訂單內容。"""

    list_display = ("id", "user", "session_key", "email", "total_amount", "status", "created_at")
    list_filter = ("status",)
    inlines = [OrderItemInline]


class CartItemInline(admin.TabularInline):
    """購物車內的商品項目，方便直接在後台檢查目前 session 購物車內容。"""

    model = CartItem
    extra = 0
    fields = ("product", "quantity")


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    """購物車管理：訪客購物車以 session_key 識別。"""

    list_display = ("id", "session_key", "user", "created_at")
    inlines = [CartItemInline]
