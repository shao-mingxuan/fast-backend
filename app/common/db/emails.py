"""邮件通知数据（模拟发送记录）"""

from datetime import timedelta

from .helpers import BASE, format_datetime


def seed_emails() -> list:
    items = [
        ("editor01@example.com", "新订单提醒", "您有新的待发货订单，请及时处理。"),
        ("viewer01@example.com", "优惠券发放通知", "您已获得一张满 100 减 20 优惠券，请在有效期内使用。"),
        ("admin@example.com", "系统巡检报告", "系统运行正常，各项指标均在预期范围内。"),
    ]
    emails = []
    for idx, (to, subject, content) in enumerate(items, start=1):
        sent = BASE - timedelta(hours=idx * 3)
        emails.append({
            "id": str(idx),
            "to": to,
            "subject": subject,
            "content": content,
            "attachmentIds": [],
            "attachmentNames": [],
            "status": "sent",
            "sender": "admin",
            "sentAt": format_datetime(sent),
            "createdAt": format_datetime(sent),
        })
    return emails
