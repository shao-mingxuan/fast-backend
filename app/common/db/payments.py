"""支付流水数据（由订单派生）"""

import random

from .helpers import METHOD_NAMES, METHOD_PREFIX, parse_datetime, format_datetime


def seed_payments(orders: list) -> list:
    payments = []
    seq = 0

    def build(order: dict, status: str) -> dict:
        nonlocal seq
        seq += 1
        created = parse_datetime(order["createdAt"])
        channel = order["paymentMethod"]
        paid_at = order["paidAt"] if status in ("success", "refunded") else None
        trade_no = f"{METHOD_PREFIX[channel]}{random.randrange(10 ** 15, 10 ** 16)}" if paid_at else ""
        return {
            "id": str(seq),
            "paymentNo": f"PAY{created.strftime('%Y%m%d')}{seq:05d}",
            "orderId": order["id"],
            "orderNo": order["orderNo"],
            "customerName": order["customerName"],
            "amount": order["totalAmount"],
            "channel": channel,
            "channelName": METHOD_NAMES[channel],
            "status": status,
            "tradeNo": trade_no,
            "paidAt": paid_at,
            "remark": "支付失败：余额不足" if status == "failed" else "",
            "createdAt": order["createdAt"],
            "updatedAt": paid_at or order["createdAt"],
        }

    for order in orders:
        status = order["status"]
        if status == "pending":
            roll = random.random()
            if roll < 0.55:
                payments.append(build(order, "pending"))
            elif roll < 0.65:
                payments.append(build(order, "failed"))
        elif status == "cancelled":
            if random.random() < 0.3:
                payments.append(build(order, "closed"))
        elif status == "refunded":
            payments.append(build(order, "refunded"))
        else:
            payments.append(build(order, "success"))

    return payments
