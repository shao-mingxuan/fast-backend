"""订单数据（含商品明细、收货信息、时间线与进度节点）"""

import random
from datetime import timedelta

from .helpers import BASE, COMPANY_PREFIX, EXPRESS_COMPANIES, METHOD_NAMES, format_datetime

ORDER_STATUS_POOL = [
    "pending", "paid", "shipped", "completed", "completed", "completed",
    "cancelled", "refunding", "refunded",
]
CHANNELS = ["小程序", "APP", "网页", "H5"]
METHODS = ["wechat", "alipay", "unionpay", "balance"]
PROVINCES = ["上海市浦东新区", "北京市朝阳区", "广州市天河区", "深圳市南山区", "杭州市西湖区", "成都市武侯区"]
REMARKS = ["", "", "", "请尽快发货", "需要开具发票", "工作日送达"]
REFUND_REASONS = ["不想要了", "商品与描述不符", "质量问题", "尺码不合适", "物流太慢"]


def _cap(value):
    return min(value, BASE)


def seed_orders(customers: list, products: list) -> list:
    orders = []
    for i in range(120):
        customer = customers[i % len(customers)]
        status = random.choice(ORDER_STATUS_POOL)
        payment_method = random.choice(METHODS)
        channel = random.choice(CHANNELS)
        created = BASE - timedelta(days=i)

        # 订单商品明细
        count = random.randrange(1, 4)
        chosen = random.sample(products, count)
        items = []
        for product in chosen:
            quantity = random.randrange(1, 4)
            items.append({
                "productId": product["id"],
                "productName": product["name"],
                "sku": product["sku"],
                "spec": random.choice(["默认", "标准版", "尊享版", "经典款"]),
                "price": product["price"],
                "quantity": quantity,
            })
        product_amount = round(sum(item["price"] * item["quantity"] for item in items), 2)
        freight = 0 if product_amount >= 99 else 12
        discount_amount = random.choice([0, 0, 0, 5, 10, 20, 30])
        total_amount = round(max(0.01, product_amount + freight - discount_amount), 2)
        product_count = sum(item["quantity"] for item in items)

        paid_at = None
        shipped_at = None
        completed_at = None
        cancelled_at = None
        refund_from = ""
        refund_status = "none"
        logistics_company = ""
        logistics_no = ""
        ship_status = "unshipped"

        if status in ("paid", "shipped", "completed", "refunding", "refunded"):
            paid_at = _cap(created + timedelta(minutes=random.randrange(1, 31)))
            pay_status = "paid"
        elif status == "cancelled":
            pay_status = "closed"
            cancelled_at = _cap(created + timedelta(minutes=random.randrange(10, 60)))
        else:
            pay_status = "unpaid"

        if status in ("refunding", "refunded"):
            refund_from = random.choice(["paid", "shipped", "completed"])
            if status == "refunded":
                refund_status = "refunded"
            else:
                refund_status = "applying" if random.random() < 0.5 else "processing"

        need_ship = status in ("shipped", "completed") or (
            status in ("refunding", "refunded") and refund_from in ("shipped", "completed")
        )
        if need_ship and paid_at:
            shipped_at = _cap(paid_at + timedelta(hours=random.randrange(2, 25)))
            ship_status = "shipped"
            logistics_company = random.choice(EXPRESS_COMPANIES)
            logistics_no = f"{COMPANY_PREFIX[logistics_company]}{random.randrange(10 ** 11, 10 ** 12)}"

        if status == "completed" or (status in ("refunding", "refunded") and refund_from == "completed"):
            if shipped_at:
                completed_at = _cap(shipped_at + timedelta(days=random.randrange(1, 4)))
                ship_status = "signed"

        # 时间线
        timeline = [{"title": "提交订单", "time": format_datetime(created), "operator": "买家",
                     "description": "订单创建成功，等待支付"}]
        if paid_at:
            timeline.append({"title": "支付成功", "time": format_datetime(paid_at), "operator": "买家",
                             "description": f"{METHOD_NAMES[payment_method]}支付 ¥{total_amount}"})
        if shipped_at:
            timeline.append({"title": "商品发货", "time": format_datetime(shipped_at), "operator": "admin",
                             "description": f"{logistics_company} 已发货，运单号 {logistics_no}"})
        if completed_at:
            timeline.append({"title": "确认收货", "time": format_datetime(completed_at), "operator": "买家",
                             "description": "买家已确认收货，订单完成"})
        if cancelled_at:
            timeline.append({"title": "取消订单", "time": format_datetime(cancelled_at), "operator": "系统",
                             "description": "订单超时未支付，自动取消"})
        if status in ("refunding", "refunded"):
            anchor = completed_at or shipped_at or paid_at or created
            refund_time = _cap(anchor + timedelta(hours=random.randrange(1, 24)))
            reason = random.choice(REFUND_REASONS)
            timeline.append({"title": "申请退款", "time": format_datetime(refund_time), "operator": "买家",
                             "description": f"退款金额 ¥{total_amount}，退款原因：{reason}"})
            if status == "refunded":
                finish_time = _cap(refund_time + timedelta(hours=random.randrange(1, 24)))
                timeline.append({"title": "退款完成", "time": format_datetime(finish_time), "operator": "admin",
                                 "description": f"退款 ¥{total_amount} 已原路退回"})
        timeline.sort(key=lambda event: event["time"])

        orders.append({
            "id": str(i + 1),
            "orderNo": f"ORD{created.strftime('%Y%m%d')}{i + 1:04d}",
            "customerId": customer["id"],
            "customerName": customer["name"],
            "memberLevel": customer["memberLevel"],
            "channel": channel,
            "items": items,
            "productAmount": product_amount,
            "freight": freight,
            "discountAmount": discount_amount,
            "totalAmount": total_amount,
            "productCount": product_count,
            "status": status,
            "payStatus": pay_status,
            "shipStatus": ship_status,
            "refundStatus": refund_status,
            "refundFrom": refund_from,
            "paymentMethod": payment_method,
            "couponId": "",
            "couponName": "",
            "couponCode": "",
            "couponDiscount": 0,
            "couponRedeemed": False,
            "stockDeducted": status in ("paid", "shipped", "completed", "refunding"),
            "benefitsApplied": status in ("paid", "shipped", "completed", "refunding"),
            "receiverName": customer["name"],
            "receiverPhone": customer["phone"],
            "receiverAddress": f"{random.choice(PROVINCES)}张江路{random.randrange(1, 999)}号",
            "logisticsCompany": logistics_company,
            "logisticsNo": logistics_no,
            "remark": random.choice(REMARKS),
            "timeline": timeline,
            "paidAt": format_datetime(paid_at) if paid_at else None,
            "shippedAt": format_datetime(shipped_at) if shipped_at else None,
            "completedAt": format_datetime(completed_at) if completed_at else None,
            "cancelledAt": format_datetime(cancelled_at) if cancelled_at else None,
            "createdAt": format_datetime(created),
            "updatedAt": timeline[-1]["time"],
        })
    return orders
