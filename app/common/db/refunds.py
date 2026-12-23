"""退款单数据（由订单派生）"""

import random
from datetime import timedelta

from .helpers import BASE, format_datetime, parse_datetime

REFUND_REASONS = ["不想要了", "商品与描述不符", "质量问题", "尺码不合适", "物流太慢"]


def seed_refunds(orders: list) -> list:
    refunds = []
    seq = 0

    for order in orders:
        if order["status"] not in ("refunding", "refunded"):
            continue
        seq += 1
        if order["status"] == "refunded":
            status = "refunded"
        elif order["refundStatus"] == "processing":
            status = "refunding"
        else:
            status = "pending_review"

        anchor = (
            parse_datetime(order["completedAt"])
            if order["completedAt"]
            else parse_datetime(order["shippedAt"])
            if order["shippedAt"]
            else parse_datetime(order["paidAt"] or order["createdAt"])
        )
        created = min(BASE, anchor + timedelta(hours=random.randrange(1, 24)))
        created_str = format_datetime(created)
        rtype = random.choice(["refund_only", "return_refund"])
        operator = "买家"
        timeline = [{
            "title": "提交退款申请",
            "time": created_str,
            "operator": operator,
            "description": f"{operator}申请{'仅退款' if rtype == 'refund_only' else '退货退款'}，金额 ¥{order['totalAmount']}",
        }]
        reviewed_at = None
        reviewer = None
        if status in ("refunding", "refunded"):
            reviewed_at = format_datetime(min(BASE, created + timedelta(hours=random.randrange(1, 12))))
            reviewer = "admin"
            timeline.append({
                "title": "审核通过", "time": reviewed_at, "operator": reviewer,
                "description": "平台已同意退款申请，等待财务打款",
            })
        if status == "refunded":
            finish_at = format_datetime(min(BASE, parse_datetime(reviewed_at) + timedelta(hours=random.randrange(1, 12))))
            timeline.append({
                "title": "退款完成", "time": finish_at, "operator": reviewer,
                "description": f"退款 ¥{order['totalAmount']} 已原路退回买家账户",
            })
        updated_at = timeline[-1]["time"]

        refunds.append({
            "id": str(seq),
            "refundNo": f"RF{created.strftime('%Y%m%d')}{seq:04d}",
            "orderId": order["id"],
            "orderNo": order["orderNo"],
            "customerName": order["customerName"],
            "memberLevel": order["memberLevel"],
            "amount": order["totalAmount"],
            "type": rtype,
            "reason": random.choice(REFUND_REASONS),
            "status": status,
            "evidence": "",
            "reviewedAt": reviewed_at,
            "reviewer": reviewer,
            "rejectReason": None,
            "timeline": timeline,
            "createdAt": created_str,
            "updatedAt": updated_at,
        })
    return refunds
