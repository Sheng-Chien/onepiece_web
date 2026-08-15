"""綠界科技 ECPay 信用卡金流串接（AioCheckOut / CheckMacValue 簽章）。

官方文件：https://developers.ecpay.com.tw/

獨立成一個模組（不直接寫在 views.py），是因為這裡的簽章演算法是純函式、
跟 Django request/response 完全無關，方便單獨寫單元測試驗證正確性，
之後如果要串第二家金流商，也不會混在一起。
"""
import hashlib
from datetime import datetime
from urllib.parse import quote_plus

from django.conf import settings
from django.urls import reverse

# ECPay 的 CheckMacValue 演算法沿用 .NET 的 UrlEncode 規則：
# 這些字元 .NET 不會百分比編碼，但 Python 的 urllib.parse.quote_plus 預設會，
# 所以編碼完之後要把這幾個字元的 %XX 換回原字元；
# 反過來 `~` 是 .NET 會編碼、但 Python 不會編碼的字元，所以要手動編碼它。
_DOTNET_UNRESERVED = {
    "%21": "!",
    "%2a": "*",
    "%28": "(",
    "%29": ")",
    "%2d": "-",
    "%5f": "_",
    "%2e": ".",
}


def _dotnet_url_encode_lower(raw: str) -> str:
    """模擬 .NET `UrlEncode` 的百分比編碼規則（ECPay 官方範例程式碼用的規則）。"""
    encoded = quote_plus(raw).lower()
    encoded = encoded.replace("~", "%7e")
    for pattern, char in _DOTNET_UNRESERVED.items():
        encoded = encoded.replace(pattern, char)
    return encoded


def generate_check_mac_value(params: dict) -> str:
    """依 ECPay 規則計算 CheckMacValue（`EncryptType=1` -> SHA256）。

    步驟：
    1. 排除 params 裡本來就有的 CheckMacValue（重新計算時不能把舊值算進去）。
    2. 依 key 的字母順序（A-Z）排序。
    3. 組成 ``HashKey=xxx&key1=value1&...&HashIV=yyy``。
    4. 用 .NET UrlEncode 規則做百分比編碼、轉小寫。
    5. SHA256 雜湊，結果轉大寫。
    """
    filtered = {k: v for k, v in params.items() if k != "CheckMacValue"}
    sorted_items = sorted(filtered.items(), key=lambda pair: pair[0])
    raw = (
        f"HashKey={settings.ECPAY_HASH_KEY}&"
        + "&".join(f"{key}={value}" for key, value in sorted_items)
        + f"&HashIV={settings.ECPAY_HASH_IV}"
    )
    encoded = _dotnet_url_encode_lower(raw)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest().upper()


def build_aio_checkout_params(order, return_url: str, client_back_url: str) -> dict:
    """組出送給 ECPay `AioCheckOut/V5` 的完整表單欄位（含簽章）。

    ``order.merchant_trade_no`` 必須在呼叫這個函式之前就已經產生並存檔，
    因為它同時是我們反查訂單、也是送給 ECPay 的欄位，兩邊要一致。
    """
    item_names = "#".join(
        f"{item.product_name} x {item.quantity}" for item in order.items.all()
    )
    params = {
        "MerchantID": settings.ECPAY_MERCHANT_ID,
        "MerchantTradeNo": order.merchant_trade_no,
        "MerchantTradeDate": datetime.now().strftime("%Y/%m/%d %H:%M:%S"),
        "PaymentType": "aio",
        "TotalAmount": int(order.total_amount),
        "TradeDesc": "漫遊日本線上購物",
        "ItemName": item_names or "商品",
        "ReturnURL": return_url,
        "ClientBackURL": client_back_url,
        "ChoosePayment": "Credit",
        "EncryptType": 1,
    }
    params["CheckMacValue"] = generate_check_mac_value(params)
    return params


def verify_notify_check_mac_value(payload: dict) -> bool:
    """驗證 ECPay Server 通知（webhook）帶來的 CheckMacValue 是否正確。"""
    received = payload.get("CheckMacValue", "")
    expected = generate_check_mac_value(payload)
    return received.upper() == expected


def build_absolute_url(request, view_name: str, **kwargs) -> str:
    """組出給 ECPay 用的絕對網址（ReturnURL/ClientBackURL 都必須是完整網址）。"""
    return request.build_absolute_uri(reverse(view_name, kwargs=kwargs))
