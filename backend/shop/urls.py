"""URL routes for the shop app.

Page routes (step 5) plus the ``/api/...`` JSON endpoints for the cart
(step 6): ``cart_add`` / ``cart_detail`` / ``cart_remove`` / ``checkout``.
"""
from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("shop/", views.shop_page, name="shop_page"),
    path("checkout/", views.checkout_page, name="checkout_page"),
    path("about/", views.about_page, name="about_page"),
    path("about-miyazaki/", views.about_miyazaki, name="about_miyazaki"),
    path("love/", views.love_page, name="love_page"),
    path("recommend/", views.recommend_page, name="recommend_page"),
    path("trips/", views.trips_page, name="trips_page"),
    # --- Cart JSON API (step 6) ---
    path("api/products/", views.product_list, name="api_product_list"),
    path("api/cart/", views.cart_detail, name="api_cart_detail"),
    path("api/cart/add/", views.cart_add, name="api_cart_add"),
    path("api/cart/remove/", views.cart_remove, name="api_cart_remove"),
    path("api/checkout/", views.checkout, name="api_checkout"),
]
