"""
Dashboard 模块路由
GET /api/dashboard/overview        经营概览
GET /api/dashboard/trends          交易趋势
GET /api/dashboard/pie             访问来源
GET /api/dashboard/ranking         热销商品 / 高价值会员排行
GET /api/dashboard/todos           运营待办
GET /api/dashboard/order-status    订单状态分布
GET /api/dashboard/payment-channels 支付渠道分布
GET /api/dashboard/recent-orders   最新订单
GET /api/dashboard/stock-alerts    库存预警
"""

import random
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.common.db import db
from app.common.deps import auth_required
from app.common.utils import success, today_str

router = APIRouter()

STATUS_NAMES = [
    ("pending", "待付款"),
    ("paid", "待发货"),
    ("shipped", "已发货"),
    ("completed", "已完成"),
    ("cancelled", "已取消"),
    ("refunding", "退款中"),
    ("refunded", "已退款"),
]


@router.get("/overview")
def overview(_user: dict = Depends(auth_required)):
    today = today_str()
    today_orders = [o for o in db.orders if o["createdAt"].startswith(today)]
    valid_orders = [o for o in db.orders if o["status"] != "cancelled"]
    counts: dict = {}
    for o in db.orders:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    pending_refunds = [r for r in db.refunds if r["status"] in ("pending_review", "refunding")]
    low_stock = [p for p in db.products if p["stock"] <= p.get("warningStock", 20)]
    total_revenue = round(sum(o["totalAmount"] for o in valid_orders), 2)
    return success({
        "todayOrders": len(today_orders),
        "todayRevenue": round(sum(o["totalAmount"] for o in today_orders if o["status"] != "cancelled"), 2),
        "totalOrders": len(db.orders),
        "totalRevenue": total_revenue,
        "avgOrderValue": round(total_revenue / len(valid_orders), 2) if valid_orders else 0,
        "totalUsers": len(db.users),
        "totalMembers": len(db.customers),
        "totalProducts": len(db.products),
        "onSaleProducts": sum(1 for p in db.products if p["status"] == "on_sale"),
        "totalArticles": len(db.articles),
        "totalVisits": random.randrange(100000) + 20000,
        "pendingShip": counts.get("paid", 0),
        "pendingRefund": len(pending_refunds),
        "logisticsException": sum(1 for s in db.shipments if s["status"] == "exception"),
        "lowStock": len(low_stock),
        "userGrowth": 12.5,
        "orderGrowth": 8.3,
        "revenueGrowth": 15.2,
        "visitGrowth": -2.1,
        "customerGrowth": 6.7,
    })


@router.get("/todos")
def todos(_user: dict = Depends(auth_required)):
    counts: dict = {}
    for o in db.orders:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    pending_review = sum(1 for r in db.refunds if r["status"] == "pending_review")
    refunding = sum(1 for r in db.refunds if r["status"] == "refunding")
    exception = sum(1 for s in db.shipments if s["status"] == "exception")
    pending_pickup = sum(1 for s in db.shipments if s["status"] == "pending_pickup")
    low_stock = sum(1 for p in db.products if p["stock"] <= p.get("warningStock", 20))
    pending_payment = sum(1 for p in db.payments if p["status"] == "pending")
    return success([
        {"key": "ship", "title": "待发货订单", "count": counts.get("paid", 0), "path": "/trade/order", "type": "warning", "desc": "已付款等待发货"},
        {"key": "refund", "title": "待审核退款", "count": pending_review, "path": "/trade/refund", "type": "error", "desc": "退款申请等待处理"},
        {"key": "refunding", "title": "退款处理中", "count": refunding, "path": "/trade/refund", "type": "processing", "desc": "审核通过等待打款"},
        {"key": "logistics", "title": "物流异常运单", "count": exception, "path": "/trade/logistics", "type": "error", "desc": "运输异常需跟进"},
        {"key": "pickup", "title": "待揽收运单", "count": pending_pickup, "path": "/trade/logistics", "type": "warning", "desc": "等待快递揽收"},
        {"key": "payment", "title": "待支付流水", "count": pending_payment, "path": "/trade/payment", "type": "processing", "desc": "支付结果待确认"},
        {"key": "stock", "title": "库存预警商品", "count": low_stock, "path": "/product/list", "type": "warning", "desc": "库存低于预警值"},
        {"key": "pending_order", "title": "待付款订单", "count": counts.get("pending", 0), "path": "/trade/order", "type": "processing", "desc": "订单等待买家付款"},
    ])


@router.get("/trends")
def trends(period: Optional[str] = Query(default="month"), _user: dict = Depends(auth_required)):
    if period == "week":
        labels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        visits = [random.randrange(2000) + 500 for _ in labels]
        orders = [random.randrange(500) + 100 for _ in labels]
        revenue = [random.randrange(20000) + 5000 for _ in labels]
    else:
        labels = ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"]
        visits = [random.randrange(5000) + 1000 for _ in labels]
        orders = [random.randrange(2000) + 200 for _ in labels]
        revenue = [random.randrange(80000) + 10000 for _ in labels]

    return success({"labels": labels, "visits": visits, "orders": orders, "revenue": revenue})


@router.get("/pie")
def pie(_user: dict = Depends(auth_required)):
    return success([
        {"name": "直接访问", "value": random.randrange(2000) + 500},
        {"name": "邮件营销", "value": random.randrange(800) + 200},
        {"name": "搜索引擎", "value": random.randrange(3000) + 1000},
        {"name": "社交媒体", "value": random.randrange(1500) + 300},
        {"name": "视频广告", "value": random.randrange(500) + 100},
    ])


@router.get("/order-status")
def order_status(_user: dict = Depends(auth_required)):
    counts: dict = {}
    for o in db.orders:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    return success([
        {"name": label, "value": counts.get(key, 0), "status": key}
        for key, label in STATUS_NAMES
    ])


@router.get("/payment-channels")
def payment_channels(_user: dict = Depends(auth_required)):
    names = [("wechat", "微信支付", "#07c160"), ("alipay", "支付宝", "#1677ff"),
             ("unionpay", "银联支付", "#fa541c"), ("balance", "余额支付", "#722ed1")]
    result = []
    for key, name, color in names:
        records = [p for p in db.payments if p["channel"] == key and p["status"] in ("success", "refunded")]
        result.append({
            "key": key,
            "name": name,
            "color": color,
            "value": len(records),
            "amount": round(sum(p["amount"] for p in records), 2),
        })
    return success(result)


@router.get("/recent-orders")
def recent_orders(_user: dict = Depends(auth_required)):
    items = db.orders[:8]
    return success([
        {
            "id": o["id"], "orderNo": o["orderNo"], "customerName": o["customerName"],
            "memberLevel": o.get("memberLevel"), "totalAmount": o["totalAmount"],
            "productCount": o["productCount"], "status": o["status"],
            "paymentMethod": o.get("paymentMethod"), "channel": o.get("channel"),
            "createdAt": o["createdAt"],
        }
        for o in items
    ])


@router.get("/stock-alerts")
def stock_alerts(_user: dict = Depends(auth_required)):
    alerts = [p for p in db.products if p["stock"] <= p.get("warningStock", 20)]
    alerts.sort(key=lambda p: p["stock"])
    return success([
        {"id": p["id"], "name": p["name"], "sku": p["sku"], "stock": p["stock"],
         "warningStock": p.get("warningStock", 20), "categoryName": p.get("categoryName", "")}
        for p in alerts[:8]
    ])


@router.get("/ranking")
def ranking(_user: dict = Depends(auth_required)):
    top_products = sorted(db.products, key=lambda p: p["sales"], reverse=True)[:5]
    top_customers = sorted(db.customers, key=lambda c: c.get("totalPurchase", 0), reverse=True)[:5]
    return success({
        "topProducts": [
            {"name": p["name"], "sales": p["sales"], "amount": round(p["sales"] * p["price"], 2)}
            for p in top_products
        ],
        "topCustomers": [
            {"name": c["name"], "amount": c["totalPurchase"]}
            for c in top_customers
        ],
    })
