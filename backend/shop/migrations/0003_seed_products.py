# Data migration: seed the 12 test products that used to live in products.js.

from django.db import migrations

# Snapshot of the 12 products previously hard-coded in products.js.
# Keeping this list here (rather than importing products.js) keeps the
# migration self-contained and reproducible on any machine/database.
PRODUCTS = [
    {"name": "來吧…!就由我們來當對手!!!", "price": 100, "image": "img/四皇紅髮香克斯.png"},
    {"name": "橡膠巨人", "price": 200, "image": "img/四皇草帽魯夫.png"},
    {"name": "十字公會", "price": 300, "image": "img/四皇小丑巴奇.png"},
    {"name": "是我的時代啦!!!!", "price": 400, "image": "img/四皇黑鬍子.png"},
    {"name": "白星公主", "price": 100, "image": "img/白星.png"},
    {"name": "妮可・羅賓", "price": 200, "image": "img/妮可羅賓.png"},
    {"name": "娜美", "price": 300, "image": "img/娜美.png"},
    {"name": "波雅・漢考克", "price": 400, "image": "img/波雅漢考克.png"},
    {"name": "克比", "price": 100, "image": "img/克比.png"},
    {"name": "香吉士", "price": 200, "image": "img/香吉士.png"},
    {"name": "羅羅亞・索隆", "price": 300, "image": "img/索隆.png"},
    {"name": "薩波", "price": 400, "image": "img/薩波.png"},
]


def seed_products(apps, schema_editor):
    Product = apps.get_model("shop", "Product")
    for data in PRODUCTS:
        Product.objects.get_or_create(
            name=data["name"],
            defaults={"price": data["price"], "image": data["image"]},
        )


def remove_seeded_products(apps, schema_editor):
    Product = apps.get_model("shop", "Product")
    names = [data["name"] for data in PRODUCTS]
    Product.objects.filter(name__in=names).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("shop", "0002_alter_product_image"),
    ]

    operations = [
        migrations.RunPython(seed_products, remove_seeded_products),
    ]
