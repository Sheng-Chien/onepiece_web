"""結帳完成通知信（開發計畫步驟 14）。

獨立成一個模組（而不是直接寫在 views.py 裡），是為了：
- 之後量大要改成非同步寄送時，只需把這個函式包成 Celery task
  （例如 ``send_order_confirmation_email.delay(order.id)``），
  不用動 `checkout` view 的邏輯。
- 方便單獨測試寄信內容，不用每次都跑一次完整的 checkout API。
"""
import logging

from django.core.mail import send_mail
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def send_order_confirmation_email(order):
    """寄送純文字的訂單確認信給 ``order.email``。

    ``order.email`` 是訪客結帳時自行填寫的選填欄位，沒有填就直接跳過，
    不會拋例外，也不會影響訂單已經建立成功的事實（呼叫端一樣要用
    try/except 包住，避免 Gmail 帳密設定錯誤時讓整個結帳 API 500）。
    """
    if not order.email:
        return

    subject = f"【漫遊日本】訂單確認 #{order.id}"
    message = render_to_string("emails/order_confirmation.txt", {"order": order})
    send_mail(subject, message, None, [order.email])
    logger.info("Order #%s confirmation email sent to %s", order.id, order.email)
