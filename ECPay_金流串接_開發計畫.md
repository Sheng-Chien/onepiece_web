# 綠界科技 ECPay 金流串接｜開發計畫與操作紀錄

> 延續 [`Django_MySQL_購物車串接_開發計畫.md`](./Django_MySQL_購物車串接_開發計畫.md) 的步驟 14（結帳通知信）之後，
> 幫「買物かご」結帳流程接上真正的信用卡收單。金流商選用 **綠界科技 ECPay**，
> 目前只串「信用卡（一次付清）」，使用官方公開的**測試環境（Stage）**帳密，
> 尚未申請正式商店代號。

## 目錄

1. [整體流程（時序圖）](#整體流程時序圖)
2. [Model 變更](#1-model-變更)
3. [環境變數設定](#2-環境變數設定)
4. [簽章模組 `shop/ecpay.py`](#3-簽章模組-shopecpaypy)
5. [Views / URLs](#4-views--urls)
6. [前端改動](#5-前端改動)
7. [自動化測試](#6-自動化測試)
8. [手動測試指引（ngrok + 測試信用卡）](#7-手動測試指引ngrok--測試信用卡)
9. [之後要接正式環境要改什麼](#8-之後要接正式環境要改什麼)

---

## 整體流程（時序圖）

```mermaid
sequenceDiagram
    participant U as 使用者瀏覽器
    participant D as Django (checkout / payment_ecpay_*)
    participant E as ECPay 收銀台

    U->>D: POST /api/checkout/ (email?)
    D->>D: 建立 Order(status=awaiting_payment) + OrderItem，清空購物車
    D-->>U: { order_id, payment_url }
    U->>D: GET payment_url (=/payment/ecpay/<id>/create/)
    D-->>U: 隱藏表單（含 CheckMacValue），JS 自動 submit
    U->>E: POST 表單參數 -> ECPay 收銀台
    Note over U,E: 使用者在 ECPay 頁面輸入測試信用卡資訊
    E-->>D: POST /payment/ecpay/notify/ (Server 通知，非瀏覽器)
    D->>D: 驗證 CheckMacValue -> Order.status=paid，寄確認信
    D-->>E: "1|OK"
    E-->>U: 302 導回 ClientBackURL (=/payment/ecpay/<id>/return/)
    U->>D: GET /payment/ecpay/<id>/return/
    D-->>U: 顯示付款結果頁（並用 /api/orders/<id>/status/ 輪詢確認）
```

**關鍵觀念**：真正代表「有收到錢」的，是 ECPay 主動打來的 **Server 端通知**
（`ReturnURL` -> `payment_ecpay_notify`），不是使用者瀏覽器被導回來的那個網址
（`ClientBackURL` -> `payment_ecpay_return`）。後者只是給人看的頁面，使用者
中途關掉分頁、或訊號中斷導致沒被導回來，都不影響 Server 通知照樣會送達。

---

## 1. Model 變更

檔案：[`backend/shop/models.py`](./backend/shop/models.py)

`Order.status` 新增兩個狀態，並新增 3 個欄位：

```python
STATUS_CHOICES = [
    ("pending", "待處理"),
    ("awaiting_payment", "待付款"),   # 新增：訂單建立、還沒付款
    ("paid", "已付款"),
    ("failed", "付款失敗"),           # 新增
    ("cancelled", "已取消"),
]

merchant_trade_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
ecpay_trade_no = models.CharField(max_length=30, null=True, blank=True)
paid_at = models.DateTimeField(null=True, blank=True)
```

- `merchant_trade_no`：我們送給 ECPay 的訂單編號（ECPay 規定限英數字、長度 ≤ 20），
  之後從 Server 通知反查是哪一筆 `Order` 就是靠這欄位。
- `ecpay_trade_no`：ECPay 那邊自己的交易編號，對帳/客服用。
- `paid_at`：收到付款成功通知的時間。

Migration：`shop/migrations/0005_order_ecpay_trade_no_order_merchant_trade_no_and_more.py`
（已用 `makemigrations` / `migrate` 產生並套用）。

---

## 2. 環境變數設定

檔案：[`backend/mysite/settings.py`](./backend/mysite/settings.py)、[`backend/.env.example`](./backend/.env.example)

```python
ECPAY_MERCHANT_ID = os.environ.get('ECPAY_MERCHANT_ID', '2000132')
ECPAY_HASH_KEY = os.environ.get('ECPAY_HASH_KEY', '5294y06JbISpM5x9')
ECPAY_HASH_IV = os.environ.get('ECPAY_HASH_IV', 'v77hoKGq4kWxNNIS')
ECPAY_API_URL = os.environ.get(
    'ECPAY_API_URL', 'https://payment-stage.ecpay.com.tw/Cashier/AioCheckOut/V5'
)
```

預設值就是 ECPay **官方公開的測試環境**帳密，所以本機開發不用另外申請帳號、
不用設定任何環境變數就能整套串通。之後申請到正式商店代號後，只要在
`.env`／環境變數蓋掉這 4 個值即可，程式碼完全不用改。

---

## 3. 簽章模組 `shop/ecpay.py`

檔案：[`backend/shop/ecpay.py`](./backend/shop/ecpay.py)

獨立成一個模組（不寫在 `views.py` 裡）是因為 `CheckMacValue` 簽章演算法是
純函式、跟 HTTP request/response 完全無關，方便單獨寫單元測試，之後如果要
再串第二家金流商也不會混在一起。

提供 4 個函式：

| 函式 | 用途 |
|---|---|
| `generate_check_mac_value(params)` | 依 ECPay 規則（排序 → 組字串 → .NET 風格 URL encode → SHA256 → 轉大寫）計算簽章 |
| `build_aio_checkout_params(order, return_url, client_back_url)` | 組出送去 `AioCheckOut/V5` 的完整表單欄位（含簽章） |
| `verify_notify_check_mac_value(payload)` | 驗證 ECPay Server 通知帶來的簽章是否正確 |
| `build_absolute_url(request, view_name, **kwargs)` | 組出 `ReturnURL` / `ClientBackURL` 需要的完整網址（ECPay 不接受相對路徑） |

**ECPay 的 URL Encode 規則跟一般 RFC 3986 不一樣**（沿用 .NET 的 `UrlEncode`），
所以 Python 的 `urllib.parse.quote_plus` 編碼完之後，還要手動把
`%2d %5f %2e %21 %2a %28 %29` 這幾個 code 換回 `- _ . ! * ( )` 原字元，
這點在官方文件（[檢查碼機制說明](https://developers.ecpay.com.tw/2902/)）跟
多份社群範例（PHP/Java/.NET SDK）都有明確交叉驗證過。

---

## 4. Views / URLs

檔案：[`backend/shop/views.py`](./backend/shop/views.py)、[`backend/shop/urls.py`](./backend/shop/urls.py)

| Method | URL | View | 說明 |
|---|---|---|---|
| POST | `/api/checkout/` | `checkout` | 改為建立 `status=awaiting_payment` 的訂單，回傳 `payment_url`（**不再馬上寄確認信**） |
| GET | `/payment/ecpay/<order_id>/create/` | `payment_ecpay_create` | 組 ECPay 參數，渲染自動送出的隱藏表單 |
| POST | `/payment/ecpay/notify/` | `payment_ecpay_notify` | ECPay 的 **Server 端**付款結果通知（`@csrf_exempt`），驗簽 → 更新訂單狀態 → 寄確認信 → 回 `"1|OK"` |
| GET | `/payment/ecpay/<order_id>/return/` | `payment_ecpay_return` | 使用者付款後瀏覽器被導回的頁面（`ClientBackURL`） |
| GET | `/api/orders/<order_id>/status/` | `order_status` | 給返回頁輪詢目前訂單狀態用 |

`checkout` 原本在建立訂單後立刻寄確認信（開發計畫步驟 14），現在改成只在
`payment_ecpay_notify` 確認 `RtnCode == "1"`（代表付款成功）之後才寄，並用
`order.status != "paid"` 判斷避免 ECPay 重送通知時重複寄信。

---

## 5. 前端改動

檔案：[`backend/static/js/checkout.js`](./backend/static/js/checkout.js)

`handleCheckout()` 原本（步驟 10）在拿到結帳 API 回應後直接顯示
「結帳完成」彈跳視窗；現在改成：

```javascript
const data = await res.json();
// ... 錯誤處理省略 ...
location.href = data.payment_url; // 導去 /payment/ecpay/<id>/create/ 的隱藏表單頁
```

原本 `checkout.html` 裡的 `#checkoutModal` markup 已經移除，改成新的獨立頁面
[`backend/templates/payment/ecpay_return.html`](./backend/templates/payment/ecpay_return.html)
（付款完成後才看得到），沿用步驟 10 的 `checkout.css` 卡片樣式。

---

## 6. 自動化測試

檔案：[`backend/shop/tests.py`](./backend/shop/tests.py)

新增兩個 `TestCase`：

- `EcpayCheckMacValueTests`：驗證簽章函式本身「自洽」——同樣的參數一定算
  出同一個簽章、跟 key 的順序無關、`CheckMacValue` 欄位不會被算進去自己、
  竄改內容後驗簽會失敗。
- `EcpayNotifyViewTests`：模擬 ECPay 打 `payment_ecpay_notify`，驗證
  - 簽章正確 + `RtnCode=1` → 訂單變 `paid`、寄出確認信、回 `"1|OK"`。
  - 同一筆通知重送一次（ECPay 常見行為）→ 不會重複寄信。
  - `RtnCode=0`（付款失敗）→ 訂單變 `failed`、不寄信。
  - 簽章被竄改 → 回 `"0|CheckMacValue Error"`、訂單狀態不變。

原本步驟 12/14 的 `checkout` 測試也一併調整成驗證新的
`status=awaiting_payment` 行為（結帳當下不寄信）。

執行：

```powershell
cd backend
.\venv\Scripts\python.exe manage.py test shop -v 2
```

目前結果：**17 個測試全數通過**。

---

## 7. 手動測試指引（ngrok + 測試信用卡）

ECPay 的付款結果通知（`ReturnURL`）是**它的伺服器直接呼叫你的伺服器**，
所以本機的 `127.0.0.1:8000` 一定要先用 [ngrok](https://ngrok.com/) 開一個
公開網址，ECPay 才打得進來。

### 步驟

1. 確認 Docker 裡的 MySQL 有啟動，且 Django 開發伺服器正在跑：

   ```powershell
   docker ps
   cd backend
   .\venv\Scripts\python.exe manage.py runserver
   ```

2. 另開一個終端機，安裝並啟動 ngrok（免費版即可）：

   ```powershell
   ngrok http 8000
   ```

   會得到一組類似 `https://xxxx-xx-xx-xx-xx.ngrok-free.app` 的公開網址。

3. **暫時**修改 `backend/shop/ecpay.py` 的 `build_absolute_url`，或設定
   Django 的 `ALLOWED_HOSTS` / 用環境變數蓋掉 base URL，讓
   `request.build_absolute_uri(...)` 組出來的網址是 ngrok 網址而不是
   `127.0.0.1:8000`（最簡單的做法：直接用瀏覽器打開 ngrok 網址進行整個
   結帳流程，Django 收到的 `request` host 就會自動是 ngrok 網址）。

4. 用瀏覽器打開 `https://<ngrok 網址>/shop/`，加入商品到購物車，進到
   `/checkout/` 頁面按下「結帳」。

5. 瀏覽器會被導到 ECPay 測試收銀台，選擇「信用卡」，輸入 ECPay 官方公開
   的測試卡號：

   | 欄位 | 測試值 |
   |---|---|
   | 卡號 | `4311-9522-2222-2222` |
   | 有效期限 | 任何未來日期（例如 `12/29`） |
   | 安全碼 CVV | 任何 3 碼（例如 `222`） |
   | 3D 驗證密碼 | `1234` |

6. 付款完成後，瀏覽器會被導回 `/payment/ecpay/<order_id>/return/`，畫面會
   顯示「付款成功！」，並可以在 Django Admin 的 `Order` 列表確認：
   - `status` 變成 `paid`
   - `ecpay_trade_no` 有值
   - `paid_at` 有時間
   - 若有填 email，該信箱應該收到（或在 console 看到，視 `EMAIL_BACKEND`
     設定）訂單確認信。

> 若暫時無法申請 ngrok 或不想動 `ALLOWED_HOSTS`，也可以只驗證
> `payment_ecpay_create`（表單參數是否正確組成、`CheckMacValue` 是否跟
> 手動重算的一致）與自動化測試涵蓋的 `payment_ecpay_notify` 邏輯，
> 跳過「真的在 ECPay 頁面刷測試卡」這一步。

---

## 8. 之後要接正式環境要改什麼

1. 跟綠界申請正式特約商店，取得正式的 `MerchantID` / `HashKey` / `HashIV`。
2. 在正式環境的環境變數設定：
   - `ECPAY_MERCHANT_ID` / `ECPAY_HASH_KEY` / `ECPAY_HASH_IV`
   - `ECPAY_API_URL` 改成 `https://payment.ecpay.com.tw/Cashier/AioCheckOut/V5`
     （拿掉 `-stage`）
3. 確認正式站是用 HTTPS 網域（不能是 `127.0.0.1`），`ReturnURL` /
   `ClientBackURL` 才會是 ECPay 可以打通的公開網址，不再需要 ngrok。
4. 其餘程式碼（`ecpay.py` / `views.py` / `urls.py` / 前端）完全不用改。
